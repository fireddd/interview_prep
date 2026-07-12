# Interview Questions — week6_multiprocessing

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "Design a parallel processing framework using multiprocessing that supports task graphs with fan-out and fan-in stages. How do you minimize IPC overhead when passing large intermediate results?" — Squarepoint Capital (Day 54-55)
- "You need to run 10,000 independent data transformations across a 64-core machine. Compare multiprocessing.Pool, concurrent.futures.ProcessPoolExecutor, and a custom process manager. What are the scheduling trade-offs?" — Squarepoint Capital (Day 54)
- "Design a shared memory ring buffer for IPC between a C++ market data process and a Python analytics process. How do you handle the case where the producer is 100x faster than the consumer?" — Headlands Technologies (Day 55-56)
- "Compare the latency of multiprocessing.Queue, multiprocessing.Pipe, and mmap-based shared memory for passing 64-byte messages between two processes. Benchmark and explain the differences." — Headlands Technologies (Day 53)
- "Your trading system uses separate processes for market data handling, strategy execution, and order management. Design the IPC architecture that minimizes latency between these processes." — Flow Traders (Day 53)
- "Implement a multiprocessing-based order replay system that deterministically replays a day's worth of orders through your strategy. How do you handle time-dependent logic?" — Flow Traders (Day 54)
- "Implement a MapReduce framework for financial data analysis: map phase computes per-stock statistics, reduce phase aggregates across stocks. How do you handle the shuffle step efficiently?" — AQR Capital Management (Day 57)
- "You need to process 500GB of tick data using multiprocessing. Compare loading all data into shared memory vs memory-mapped files vs partitioning and distributing to workers. What are the memory and performance trade-offs?" — AQR Capital Management (Day 55-56)
- "Design a multiprocessing pipeline for Monte Carlo simulation where each process generates independent paths. How do you aggregate results without serializing large arrays?" — AQR Capital Management (Day 54-55)
- "Design a low-latency IPC mechanism using shared memory for passing structured market data between processes. How do you implement lock-free synchronization at the shared memory level?" — QRT (Day 55-56)
- "Implement a process pool that pre-allocates shared memory buffers for zero-copy data passing. How do you manage buffer lifecycle and handle buffer exhaustion?" — QRT (Day 54-56)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Several firms grade whether your concurrent code actually COMPILES and runs, not just pseudocode — the follow-up "twist" is the point._

- "Explain how CPython manages memory via reference counting and the GC, and the performance implications in multithreaded apps." — DE Shaw
  - ↳ Twist: leads into the GIL and alternatives for true concurrency (multiprocessing).
