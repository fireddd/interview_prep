# Interview Questions — phase5_synchronization

_Operating Systems curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Explain memory ordering guarantees on x86 (TSO). What reorderings can happen? Give a concrete example." — Jump Trading (Day 40)
- "What's a futex? Explain the fast path and slow path." — Jane Street (Day 37)
- "Explain RCU. When would you use it instead of a read-write lock?" — Citadel (Day 39)
- Implement a lock-free stack with CAS. — Jump Trading (Day 41)
- Implement a spinlock with exponential backoff. — Jump Trading (Day 36)
- Implement a spinlock with backoff. — Jane Street (Day 36)
- "What's a futex?" — Common across all firms (Day 37)
- "What's RCU?" — Common across all firms (Day 39)
- "What's a store buffer?" — Common across all firms (Day 40)
- "Compare CAS-based spinlock vs ticket lock vs MCS lock. Which scales best under high contention and why?" — HRT (Day 36)
- "You have a shared counter updated by 32 threads. Compare atomic increment, mutex-protected increment, and per-thread counters with periodic aggregation. What's the tradeoff?" — Two Sigma (Day 35-36)
- "Explain acquire and release semantics. Write pseudocode for a flag-based producer-consumer using only acquire/release instead of a full fence." — Jump Trading (Day 40)
- "What is the ABA problem in lock-free programming? How do hazard pointers or tagged pointers solve it?" — Jump Trading (Day 41)
- "Explain priority inversion with the Mars Pathfinder story. How does priority inheritance solve it and does Linux support it?" — Jane Street (Day 42)
- "When should you use a spinlock vs a mutex in a trading system? What factors drive the decision?" — Optiver/IMC (Day 36-37)
- "What's a seqlock? Why is it ideal for read-mostly data like timestamps or market data snapshots?" — HRT (Day 38, 41)
- "Describe how the Linux kernel's futex(2) uses a hash table of wait queues. What happens during contention and how does this affect tail latency?" — Citadel (Day 37)
- "You're seeing unexpected latency spikes from pthread_mutex_lock. How would you investigate whether it's falling into the slow (kernel) path?" — Tower Research (Day 37)
- "Design a wait-free reader for a shared configuration struct that a single writer updates periodically. What primitives would you use?" — DRW (Day 38, 41)
- "Implement a lock-free MPSC (multi-producer, single-consumer) queue using only CAS operations. How does the ABA problem manifest here and how do you prevent it with tagged pointers?" — Quantbox (Day 35, 41)
- "Explain the difference between acquire, release, and sequentially consistent memory orderings. Write a producer-consumer flag protocol using only acquire/release and prove it's correct on x86 and ARM." — Quantbox (Day 40)
- "What is a seqlock? Implement a seqlock for a market data snapshot (bid, ask, timestamp) where one writer updates atomically and many readers read without blocking. What memory barriers are required?" — Quantbox (Day 38, 40-41)
- "Compare ticket spinlock vs MCS lock in terms of cache line contention. Why does a ticket lock cause O(N) cache invalidations on unlock while MCS causes O(1)?" — Graviton (Day 36)
- "You have a lock-free ring buffer where the producer and consumer each maintain their own index. Explain why you need a store-release on the producer side and a load-acquire on the consumer side." — Graviton (Day 40-41)
- "Your pthread_mutex_lock shows bimodal latency: mostly <100ns but occasionally >10us. Explain the futex fast path vs slow path that causes this, and how you'd use /proc/lock_stat to measure contention." — Alphagrep (Day 37)
- "Explain epoch-based reclamation for lock-free data structures. How does it compare to hazard pointers in terms of implementation complexity and memory reclamation latency?" — Quadeye (Day 41)
- "How do per-CPU data structures avoid synchronization overhead entirely? Give an example of a per-CPU counter and explain why it doesn't need any atomic operations." — NK Securities (Day 41)
- "Explain how pthread_mutex_lock works under the hood on Linux. What role does the futex syscall play, and when does the lock avoid entering the kernel entirely?" — SIG (Day 37)
- "Describe the Linux kernel's RCU implementation in detail: how are grace periods detected, what is a quiescent state, and how does call_rcu() defer memory reclamation? What kernel data structures support this?" — DE Shaw (Day 39)
- "How would you monitor lock contention in a production system? Compare /proc/lock_stat, perf lock, and eBPF-based approaches for identifying the most contended locks." — Point72 (Day 37, 42)
- "Explain how copy-on-write and reference counting interact in a filesystem like btrfs. How does the kernel ensure consistency when multiple snapshots share the same data blocks?" — Rubrik (Day 35, 38)
- "For a trading hot path, compare the latency of: (a) spinlock with backoff, (b) futex-based mutex, (c) lock-free CAS loop, (d) seqlock for read-heavy data. When is each appropriate and what are the worst-case latencies?" — Akuna Capital (Day 36-38, 41)
- "Derive from first principles why you need memory barriers on modern CPUs. Starting from store buffers and invalidation queues, explain how reordering occurs and prove that a simple flag-based synchronization protocol breaks without barriers." — Five Rings Capital (Day 40)
- "How do you implement distributed locking across containerized trading processes? Compare file locks (flock/fcntl), shared memory mutexes with PTHREAD_PROCESS_SHARED, and external coordination services." — Squarepoint Capital (Day 37-38)
- "Explain how you would design a lock-free configuration update mechanism for a fleet of containerized trading processes. How does the writer publish updates and how do readers consume them without blocking?" — Squarepoint Capital (Day 38, 41)
- "How do futex-based locks behave when processes are in separate cgroups/containers? Explain how FUTEX_WAIT works across process boundaries with shared memory." — Squarepoint Capital (Day 37)
- "Design a lock-free SPSC ring buffer for passing FPGA-received market data to a CPU-based strategy thread. What memory barriers are needed given that the FPGA writes via DMA and the CPU reads from the same memory region?" — Headlands Technologies (Day 40-41)
- "Compare the latency of atomic CAS, spinlock with PAUSE instruction, and futex-based mutex for sub-microsecond critical sections. At what critical section length does each approach become optimal?" — Headlands Technologies (Day 35-37)
- "Explain how memory-mapped I/O (MMIO) for FPGA registers requires volatile access and memory barriers. How does this differ from normal shared memory synchronization between CPU threads?" — Headlands Technologies (Day 40)
- "You have a multi-venue trading system where order book state is shared between threads. Compare using a read-write lock vs a seqlock for protecting the order book. Which is better for a read-heavy workload?" — Flow Traders (Day 38)
- "Explain the practical considerations for choosing between a mutex and a spinlock in a production trading application. How do you measure contention in production using /proc/lock_stat?" — Flow Traders (Day 36-37)
- "Walk through debugging a deadlock in a multi-threaded trading application. What tools (gdb, /proc/[pid]/task/[tid]/status, strace) would you use to identify the lock ordering violation?" — Flow Traders (Day 37, 42)
- "How would you design synchronization for a parallel research computing pipeline where thousands of worker threads process independent data partitions but need to aggregate results? Compare per-thread accumulators vs atomic counters vs reduction trees." — AQR Capital Management (Day 35-36)
- "Explain RCU and how it could be used in a research computing framework where a configuration (e.g., model parameters) is updated infrequently while thousands of reader threads access it continuously." — AQR Capital Management (Day 39)
- "How does lock contention scale with the number of parallel worker threads in a research simulation? Explain why per-CPU or per-thread data structures are essential for scaling beyond 32+ cores." — AQR Capital Management (Day 36, 41)
- "Implement a seqlock for protecting a market data snapshot (bid, ask, last_trade, timestamp) where one writer updates atomically and many readers read without blocking. What memory ordering (acquire/release) is required on x86 vs ARM?" — QRT (Day 38, 40)
- "How would you use eBPF to trace lock contention in a production trading application? Design a probe that attaches to futex() and measures wait time distribution without modifying the application." — QRT (Day 37)
- "Compare lock-free vs wait-free data structures for a low-latency trading hot path. Give an example where a lock-free structure has unbounded worst-case latency and explain how a wait-free alternative fixes it." — QRT (Day 41)
- "Implement a counting semaphore from scratch and use it to solve the producer-consumer problem." — DE Shaw (Day 37)
- "Compare semaphores, mutexes, and condition variables — when does each apply, and what goes wrong if you misuse one?" — DE Shaw (Day 37)
- "The single-bathroom / two-groups resource-allocation problem: explain the OS allocation-policy tradeoffs, then implement a FIFO-fair solution." — Rubrik (Day 37)
- "Two queues share one fixed-size memory buffer — coordinate concurrent producers and consumers without corruption or deadlock." — Rubrik (Day 35, 37)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium (DE Shaw campus / Foresight blogs are especially rich) / LeetCode-discuss / Glassdoor / GeeksforGeeks. DE Shaw and the HFT firms probe OS/systems fundamentals hard; the follow-up "twist" is the point. `↳ Src:` links point to the source Medium article._

- "What is a semaphore and what is it used for? Distinguish binary vs counting semaphores, then contrast a semaphore with a mutex." — DE Shaw (Day 37)
  - ↳ Twist: ownership is the key difference — a mutex has an owner (only the locker unlocks, enabling priority inheritance); a semaphore does not, so any thread can post.
  - ↳ Src: [Schrödinger (D.E. Shaw) Interview Experience — Pranshu Tripathi](https://medium.com/nybles/schr%C3%B6dinger-d-e-shaw-interview-experience-on-campus-c245409d9990)
- "Solve the Dining Philosophers problem so five philosophers eat without deadlock or starvation — write compiling code." — DE Shaw (Day 42)
  - ↳ Twist: break the circular-wait condition via resource ordering (lowest-numbered fork first) or an arbitrator/waiter; be ready to argue it's also starvation-free, and the code must actually run.
- "Implement a thread-safe bounded queue — first single-producer/single-consumer, then generalize to multiple producers and consumers." — DE Shaw (Day 35, 37)
  - ↳ Twist: SPSC can be a lock-free ring buffer with release/acquire on head/tail; MPMC needs fine-grained locking or CAS with a sequence field — explain the state tradeoff between the two.
- "Dedicated ~60-minute multithreading round: two problems spanning deadlock prevention, thread safety, memory management, and synchronization." — DE Shaw (Day 35-42)
  - ↳ Twist: candidates report rejection for code that doesn't compile/run — write RUNNABLE concurrent code, not pseudocode, and reason about it under a live interviewer.
  - ↳ Src: [CDC Internship — DE Shaw — Jothi Prakash](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56)
  - ↳ Lesson: prepare OS in depth (not the night before), and note some DE Shaw rounds are on PAPER with no IDE — practice writing runnable concurrent code by hand on a whiteboard.
  - ↳ Src: [FORESIGHT(2025): Internship at D.E. Shaw — Shahil Gupta](https://medium.com/@swgiitkgp/foresight-2025-internship-at-d-e-shaw-shahil-gupta-025cf90e810d)
- "Process synchronization: what lock types are there, what is a data race, and what are compound (read-modify-write) instructions? Then — how are the CPU cache and data races / critical sections connected?" — DE Shaw (Day 35, 40)
  - ↳ Twist: the cache↔critical-section link is the hard follow-up — a data race is two cores racing on the same cache line; the coherence protocol (MESI) serializes that line, so a badly-scoped critical section turns into cache-line ping-pong. Tie the race to the hardware, not just to locks.
  - ↳ Src: [How I got Internship 2021 at DE Shaw — Harshit Verma](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
- "Explain deadlock and how you handle it — the four (Coffman) conditions, and detection vs prevention vs avoidance." — DE Shaw (Day 42)
  - ↳ Twist: know all three strategies — prevention breaks one Coffman condition (e.g. resource ordering), avoidance runs the Banker's algorithm on claimed resources, detection lets it happen then recovers; have a concrete scenario ready for each.
  - ↳ Src: [On-Campus Placement — QTE (Siddharth Singha Roy)](https://sid200026.medium.com/on-campus-placement-experience-and-preparation-strategy-part-iii-a06696283247)
  - ↳ Src: [Schrödinger (D.E. Shaw) Interview Experience — Pranshu Tripathi](https://medium.com/nybles/schr%C3%B6dinger-d-e-shaw-interview-experience-on-campus-c245409d9990)
- "When is acquire/release ordering sufficient versus seq_cst? And when is memory_order_relaxed the right choice?" — HRT / Optiver / IMC (Day 40)
  - ↳ Twist: justify that the weaker ordering is still correct — release/acquire suffices for a flag-based producer/consumer handoff; relaxed gives atomicity without ordering, correct for a statistics counter nobody synchronizes on.
- "How is ConcurrentHashMap's locking implemented, and why is a plain HashMap not thread-safe?" — Databricks (Day 39)
  - ↳ Twist: pure JVM internals — per-bucket locking / CAS with volatile value fields for lock-free reads; ground it in the Java memory model, happens-before, and volatile visibility.
- "Implement a thread-safe hash map that supports concurrent access like Java's ConcurrentHashMap." — Databricks (Day 35)
  - ↳ Twist: reported as a Staff-level System Programming (multithreading) round — get correctness first (per-bucket locks or striped locks), then justify the concurrency level and resize strategy.
