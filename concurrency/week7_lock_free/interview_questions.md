# Interview Questions — week7_lock_free

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "Design a lock-free concurrent task queue that supports multiple producers (data sources) and multiple consumers (processing workers). How does your approach differ from a locked implementation in throughput under contention?" — Squarepoint Capital (Day 61-62)
- "Implement a concurrent hash map using striped locking. How do you choose the stripe count relative to the number of cores and expected concurrency level?" — Squarepoint Capital (Day 63)
- "Implement an SPSC ring buffer with acquire/release memory ordering. Prove that sequential consistency is unnecessary for single-producer single-consumer. What changes if you move to MPSC?" — Headlands Technologies (Day 64)
- "Explain the Disruptor pattern's sequence barrier and its relationship to cache line padding. How does padding the sequence counter prevent false sharing and what's the performance impact of getting it wrong?" — Headlands Technologies (Day 64)
- "Compare hazard pointers vs epoch-based reclamation for memory management in lock-free data structures. What are the trade-offs in memory overhead and worst-case latency?" — Headlands Technologies (Day 60)
- "Design a lock-free order book data structure where price levels are updated by a single producer and queried by multiple consumers. What memory ordering guarantees do you need for consistent snapshots?" — Headlands Technologies (Day 63-64)
- "Implement a seqlock for protecting a shared market data snapshot (bid/ask/last trade). When does a seqlock outperform a reader-writer lock for this use case?" — Flow Traders (Day 63)
- "Design a concurrent order state tracker using atomic operations. Orders transition through states (pending -> acknowledged -> filled/cancelled). How do you handle concurrent state transitions safely?" — Flow Traders (Day 62)
- "Implement a sharded concurrent counter for tracking statistics across multiple parallel computations. How do you minimize contention while keeping aggregate queries efficient?" — AQR Capital Management (Day 62)
- "Design a copy-on-write data structure for sharing large read-only datasets across parallel computations. How does COW interact with Python's reference counting and GC?" — AQR Capital Management (Day 63)
- "Implement a lock-free MPMC queue for an event-driven trading system. What additional atomic operations are needed compared to SPSC, and how does this affect throughput?" — QRT (Day 64)
- "Design a lock-free concurrent skip list for maintaining a sorted order book. How do you handle concurrent insertions at adjacent positions?" — QRT (Day 63)
- "Explain the ABA problem in the context of a lock-free stack used for order recycling. Compare tagged pointers vs hazard pointers vs epoch-based reclamation for solving it." — QRT (Day 59-60)
- "Implement a lock-free atomic stack from linked-list nodes using compare-and-swap; then an atomic FIFO queue with put/get safe for multiple threads." — Rubrik (Day 60-61)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Several firms grade whether your concurrent code actually COMPILES and runs, not just pseudocode — the follow-up "twist" is the point._

- "Implement a thread-safe bounded queue with a single producer and single consumer. Now multiple producers? Multiple consumers?" — DE Shaw (Day 64)
  - ↳ Twist: SPSC (lock-free ring buffer, atomic head/tail) vs MPMC (fine-grained locking / Vyukov) — state the tradeoffs explicitly.
- "When is acquire/release ordering sufficient and when do you need seq_cst? Explain with a producer/consumer example." — HRT (Day 58)
  - ↳ Twist: justify that the weaker ordering is still correct.
- "A shared queue is a throughput bottleneck at peak — redesign it." — HRT/Optiver (Day 64)
  - ↳ Twist: lock-free SPSC ring buffer with cache-line padding; MPMC tradeoffs.
- "What is memory_order_relaxed and when would you use it?" — Optiver/IMC (Day 58)
  - ↳ Twist: atomicity without ordering, e.g. a shared statistics counter.
