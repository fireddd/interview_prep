# Interview Questions — week1_foundations

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "You're building a concurrent data pipeline that processes events from multiple sources. How do threads share state safely when each source has a different schema?" — Squarepoint Capital (Day 1-2)
- "Design a concurrent task dispatcher that assigns incoming data events to worker threads. How do you minimize contention on the dispatch queue?" — Squarepoint Capital (Day 7-8)
- "Explain the L1/L2/L3 cache hierarchy. How does cache line size affect the design of concurrent data structures?" — Headlands Technologies (Day 4)
- "Implement a spin lock with exponential backoff. When does the backoff strategy matter more than the lock algorithm itself?" — Headlands Technologies (Day 5)
- "What is mechanical sympathy? Give three examples of how ignoring CPU architecture hurts concurrent code performance." — Headlands Technologies (Day 4)
- "You have a market data feed updating 10,000 instruments per second. How do you partition work across threads so each thread handles a disjoint set of instruments?" — Flow Traders (Day 1-2)
- "Design a thread-safe order book where one thread processes market data updates and another reads the current best bid/ask. What locking strategy minimizes read latency?" — Flow Traders (Day 5-6)
- "You have a large dataset that needs to be processed in parallel. How do you split work across threads while minimizing synchronization overhead?" — AQR Capital Management (Day 1-2)
- "Design a parallel data loader that reads financial time-series from multiple files concurrently. How do you coordinate threads to avoid overloading the I/O subsystem?" — AQR Capital Management (Day 7-8)
- "Compare the latency characteristics of mutexes, spin locks, and lock-free CAS for protecting a shared counter updated by two threads. Under what conditions does each win?" — QRT (Day 5)
- "What happens at the CPU level when a thread acquires a lock that another thread on a different core holds? Trace through cache coherence and context switching." — QRT (Day 4-5)
- "Design a low-latency event notification mechanism for waking a sleeping consumer thread. Compare condition variables, futex, and eventfd. Which minimizes wake-up latency?" — QRT (Day 7)

## From reported interview experiences (2024–2026)

_Sourced from Medium interview write-ups; each item carries an `↳ Src:` link. DE Shaw's Medium footprint is unusually rich (heavy India-campus recruiting) and its loops are repeatedly described as "asking a lot of OS." (HRT/IMC concurrency depth is off-Medium, so their items above keep no Medium link.)_

- "What is a thread and a process?" (deep dive) → "What is concurrency? How is it different from parallelism? What hardware is needed for it?" — DE Shaw (Day 1)
  - ↳ Src: [How I got Internship 2021 at DE Shaw](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
  - ↳ Twist: the same round drilled process synchronization, lock types, data races, and compound instructions, then an advanced follow-up on the connection between CPU cache and data races / critical sections.
- "What is shared and what is not between threads vs processes? Heap vs stack memory?" — DE Shaw (Day 1)
  - ↳ Src: [CDC Internship — DE Shaw](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56)
- "Discuss synchronization, concurrency and deadlocks; then deadlock detection vs prevention, and ACID." — DE Shaw (Day 9)
  - ↳ Src: [On-Campus Placement Experience Part III (QTE)](https://sid200026.medium.com/on-campus-placement-experience-and-preparation-strategy-part-iii-a06696283247)
  - ↳ Lesson: DE Shaw rounds are repeatedly described as "a lot of OS," and some are on paper/whiteboard with no IDE — so your concurrent code must compile from memory, not just be directionally correct. ([Foresight 2025 — Shahil Gupta](https://medium.com/@swgiitkgp/foresight-2025-internship-at-d-e-shaw-shahil-gupta-025cf90e810d))

- "Bug-bash a buggy payment processor with intentional flaws: no lock (race on concurrent payments), no idempotency check (double charge), non-atomic check-then-act on balance (can go negative), retries not deduplicated." — Stripe (Day 2)
  - ↳ Twist: reproduce the failure first, one small change to test the hypothesis (not a rewrite); fix = a Lock + a dict keyed on idempotency_key + atomic check-and-update inside the lock.
- "Rapid-fire Java concurrency: Runnable vs Thread, wait vs notify, ThreadPoolExecutor, volatile; multithreading vs multiprocessing; thread pooling; thread affinity (CPU pinning)." — DE Shaw
- "Mutex vs spinlock — when is each right on the hot path?" — HRT (Day 5)
  - ↳ Twist: spin when the critical section is nanoseconds and contention is low; mutex to avoid burning cores otherwise.
