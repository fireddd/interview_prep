# Interview Questions — phase10_concurrent_lld

_Thread-safety / locking machine-coding rounds (45-90 min live builds) weighted to firms that grill concurrency hard (trading + infra). Each is phrased as a real design-then-extend task: build the core object under a lock, then the interviewer piles on a concurrency twist — add fine-grained locking, avoid deadlock, prevent writer starvation, make shutdown graceful, or handle a timeout. Day numbers point to the content/exercise (D76-D81) that prepares you._

- "Design a thread-safe bounded blocking queue with put/get that blocks producers when full and consumers when empty. Then the interviewer asks you to make shutdown graceful — close() drains remaining items and unblocks every waiter without losing data." — Optiver (Day 76)
- "Design a bounded blocking queue backed by a single mutex + two condition variables. Then add a get(timeout) that returns without an item if none arrives in time, and prove no lost-wakeup." — IMC (Day 76)
- "Design an SPSC/MPMC hand-off queue between market-data threads. Then the interviewer asks you to discuss making it lock-free with a ring buffer and atomics, and where false sharing would bite." — Jane Street (Day 76)
- "Design a producer/consumer queue with backpressure. Then add multiple producers and multiple consumers and show why one condition variable per side prevents a thundering-herd wakeup storm." — Jump Trading (Day 76)
- "Design a thread-safe work queue feeding a pool. Then the interviewer asks you to bound memory under a 10k-messages/sec burst so a slow consumer can't OOM the process." — Confluent (Day 76)
- "Design a thread-safe LRU cache with get/put under one lock. Then the interviewer asks you to add fine-grained striped locking so concurrent readers/writers on different keys don't serialize on a single global lock." — HRT (Day 77)
- "Design a concurrent LRU cache. Then make it safe for many concurrent readers and writers while keeping the recency list consistent, and explain the race between eviction and a concurrent hit." — Two Sigma (Day 77)
- "Design an LRU cache, then make it safe for concurrent readers/writers under heavy contention and shard it into N segments (segment-locked cache) to cut lock contention." — Citadel (Day 77)
- "Design a thread-safe fixed-capacity cache. Then the interviewer asks you to add per-entry TTL with a background reaper thread and make eviction not deadlock against a reader." — Databricks (Day 77)
- "Design a thread pool / executor with a fixed number of worker threads pulling tasks off a queue. Then the interviewer asks you to make shutdown graceful — finish in-flight tasks, reject new submits, and join every worker with no orphan threads." — Google (Day 78)
- "Design a bounded thread pool. Then add submit() returning a future the caller can wait on, and make cancellation and result-delivery thread-safe." — Two Sigma (Day 78)
- "Design an executor that runs tasks on N threads. Then the interviewer asks you to add a shutdownNow() that interrupts idle workers immediately while still draining the queue on a clean shutdown()." — Microsoft (Day 78)
- "Design a worker pool processing jobs from a blocking queue. Then bound the queue and decide the rejection policy (block the caller vs. drop vs. run-on-caller) when the pool is saturated." — Amazon (Day 78)
- "Design a bounded connection pool (max N DB connections) with acquire/release. Then the interviewer asks you to add acquire(timeout) so a caller fails fast instead of blocking forever when the pool is exhausted." — DRW (Day 79)
- "Design a connection pool using a semaphore to cap concurrency. Then guarantee a connection is always returned even if the borrower throws, and prevent a double-release from inflating the pool." — Jump Trading (Day 79)
- "Design a resource pool of scarce clients. Then the interviewer asks you to add fairness so waiters are served FIFO and no thread starves under sustained contention." — LinkedIn (Day 79)
- "Design a bounded object pool with a counting semaphore. Then add health-checking that quarantines a bad resource and refills the pool without exceeding the cap." — Amazon (Day 79)
- "Design a money-transfer between two accounts that locks both balances. Then the interviewer asks you to make it deadlock-free when two threads transfer A->B and B->A simultaneously (global lock ordering)." — Citadel (Day 80)
- "Design concurrent transfer(from, to, amount) with per-account locks. Then avoid deadlock by acquiring locks in a consistent order (by account id), and handle the self-transfer edge case." — Optiver (Day 80)
- "Design a bank ledger where many threads move money between accounts. Then the interviewer asks you to prevent deadlock and show it either via ordered lock acquisition or a tryLock-with-backoff retry loop." — DRW (Day 80)
- "Design a multi-account atomic transfer. Then discuss why ordered locking beats a single global lock at scale, and when you'd escalate to a global lock anyway to avoid lock-ordering bugs." — Tower Research (Day 80)
- "Design a read-write lock where many readers OR one writer hold it. Then the interviewer asks you to prevent writer starvation when readers arrive continuously (writer-preference / fair RW lock)." — Jane Street (Day 81)
- "Design a reader-writer lock over a hot config map. Then add reader/writer counts with a condition variable and prove no writer runs concurrently with any reader." — Two Sigma (Day 81)
- "Design a RW lock for a read-mostly cache. Then the interviewer asks you to add lock upgrade (reader wanting to become a writer) and explain the deadlock it can cause and how you'd forbid it." — HRT (Day 81)
- "Design a read-write lock guarding a routing table. Then add a tryAcquireWrite(timeout) so a writer gives up instead of blocking forever behind a stream of readers." — Tower Research (Day 81)
- "Design a thread-safe counter/store where add() is a read-modify-write. Then give me BOTH a pessimistic (lock-per-key) and an optimistic (version + compare-and-swap + retry) implementation, and tell me which you'd ship under a hot key vs a mostly-uncontended one." — Uber (Day 88)
- "Implement optimistic concurrency in memory: read a value + version, compute, then compare-and-swap only if the version is unchanged, else retry. Then explain how this is the same idea as a database version column (`SELECT ... FOR UPDATE` vs `@Version`)." — Stripe (Day 88)
- "You have many threads incrementing the same key. Walk me through why a naive read-modify-write loses updates, then fix it two ways and argue the tradeoff. How do you TEST it without a flaky race assertion?" — Optiver (Day 88)
- "Design a rate limiter (token bucket) — then make it thread-safe under 10k req/s from many threads sharing one bucket, using either a lock or a CAS loop on the token count, and discuss which scales." — IMC (Day 40, 77)
- "Design an LRU cache — then make it safe for concurrent readers/writers and discuss when a lock-free / atomics approach is worth it versus striped locking (and where false sharing hurts you)." — Jane Street (Day 77)
- "Design an in-memory counter/metrics aggregator — then make it thread-safe for many writer threads, comparing a mutex, per-thread sharded counters, and atomic fetch-add, and explain false sharing on adjacent counters." — Optiver (Day 77, 81)
- "Design a bounded seat/ticket booking service where many threads book concurrently — then guarantee no seat is ever double-booked via per-seat (striped) compare-and-set locking, and add an expiring hold-then-confirm flow." — Optiver (Day 76-81, capstone)
- "Design the concurrent booking capstone (queue + thread pool + striped seat locks), then the interviewer asks you to make shutdown graceful under load: stop accepting requests, drain the queue, finalize in-flight holds, and join all workers with the double-booking invariant intact." — Citadel (Day 76-81, capstone)
- "Design the ticket-booking system, then add a hold that times out — if a user doesn't confirm within N seconds the seat is reaped and re-offered, and show the reaper never races a concurrent confirm into a double-book." — Uber (Day 81, capstone)
- "Design a thread-safe in-memory key-value store with get/put/delete — then make range scans consistent under concurrent writes using striped locks or a read-write lock, and discuss the snapshot-vs-lock tradeoff." — Google (Day 77, 81)

## Firm × Problem coverage matrix

_Compiled from commonly reported thread-safety / locking machine-coding rounds at each firm. "Most-asked problems" are the recurring themes; day refs point to the file (D76-D81) that prepares you._

| Firm | Most-asked concurrency problems | Day refs |
| --- | --- | --- |
| Optiver | Bounded blocking queue, lock ordering / deadlock-free transfer, sharded counters & false sharing, booking capstone | D76, D80, D77, capstone |
| IMC | Blocking queue with timeout & condition variables, thread-safe rate limiter (lock vs CAS) | D76, D40/D77 |
| Jane Street | Lock-free / atomics ring-buffer queue, striped vs lock-free cache, fair read-write lock | D76, D77, D81 |
| HRT | Striped-locked LRU cache, read-write lock & lock upgrade hazard | D77, D81 |
| Jump Trading | MPMC queue & condition-variable design, semaphore connection pool with safe release | D76, D79 |
| Two Sigma | Concurrent LRU, executor with futures & cancellation, reader-writer lock | D77, D78, D81 |
| Citadel | Segment-locked cache, deadlock-free transfer, graceful-shutdown booking capstone | D77, D80, capstone |
| Tower Research | Ordered locking vs global lock tradeoffs, RW lock with write timeout | D80, D81 |
| DRW | Connection pool with acquire(timeout), deadlock-free money transfer | D79, D80 |
| Uber | Expiring hold-then-confirm booking, timeout reaping without double-book | D81, capstone |
| Google | Graceful-shutdown thread pool, thread-safe KV store with consistent scans | D78, D77/D81 |
| Amazon | Bounded thread pool & rejection policy, connection pool with health checks | D78, D79 |
| Databricks | Concurrent cache with TTL reaper, background-thread eviction safety | D77 |
| Confluent | Bounded blocking queue & backpressure under burst load | D76 |
| LinkedIn | Fair/FIFO resource pool, starvation-free waiting | D79 |
| Microsoft | Executor shutdown/shutdownNow semantics, worker interruption | D78 |

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded. Items carrying a `↳ Src:` link trace to a first-person Medium interview write-up (2024–2026)._

- "Implement a ScheduledExecutorService / in-memory task-scheduler library: schedule(task, time), scheduleAtFixedRate, scheduleWithFixedDelay; configurable worker-thread count; thread-safe; use design patterns." — Uber (Day 78)
  - ↳ Twist: the grading is on thread-safety and a correct worker pool, not the scheduling API — a delay queue guarded by a lock + condition variable, with named patterns (Strategy for the schedule policy, Command for the task).
- "Implement a class to manage trade products with properties and parameters, using self-selected data structures — then make it thread-safe and optimized." — Optiver (Day 77)
  - ↳ Src: [Optiver CDC intern (Roopak)](https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5) — started with STL maps; the multithreading requirement was introduced mid-interview as a constraint; candidate was asked to switch from Python to pseudo-C++.
  - ↳ Lesson: the "now make it thread-safe" pivot mid-round is the signature Optiver move — design the single-threaded class so a lock (or finer-grained per-bucket locking) drops in cleanly, and don't skip the `empty()`/boundary checks.
- "Design a durable single-node in-memory key-value store that survives crash / reboot." — Databricks
  - ↳ Src: "design a high-concurrency, in-memory KV store that mirrors the operational integrity of production systems like Redis or RocksDB" with ACID + snapshot isolation — [Transactional KV deep-dive (Dilip Kumar)](https://dilipkumar.medium.com/design-and-implement-transactional-style-key-value-stores-a-deep-dive-into-time-travel-and-2c12a1d18eb3).
  - ↳ Twist: the canonical progression — survive a crash → write-ahead log (WAL) + recovery on restart; make it thread-safe → `std::shared_mutex` reader-writer locking (readers don't block writers); distribute it → consistent hashing + sharding. Show the recovery path never races a concurrent writer.
