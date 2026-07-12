# Interview Questions — week3_real_world

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "Design a distributed task scheduling system where tasks have dependencies, priorities, and resource requirements. How do you handle worker failures mid-task?" — Squarepoint Capital (Day 19)
- "Implement a concurrent data pipeline framework where stages can be dynamically added or removed at runtime without stopping the pipeline." — Squarepoint Capital (Day 19-20)
- "Design an infrastructure automation system that runs deployment tasks concurrently across 500 servers. How do you implement concurrency limits, retries, and rollback?" — Squarepoint Capital (Day 21-24)
- "Implement a thread pool where task dispatch latency is under 500 nanoseconds. How do you avoid the overhead of kernel-level synchronization for waking worker threads?" — Headlands Technologies (Day 19)
- "Design a concurrent LRU cache for market data where cache misses trigger a blocking fetch but cache hits must complete in under 100 nanoseconds. How do you separate the hot path from the cold path?" — Headlands Technologies (Day 23)
- "Design a thread pool for an order management system where different order types have different processing latencies. How do you prevent slow orders from blocking fast ones?" — Flow Traders (Day 19)
- "Implement a concurrent rate limiter for order submission that enforces per-venue and global rate limits simultaneously." — Flow Traders (Day 21)
- "Build a thread-safe cache for instrument reference data that refreshes periodically. How do you ensure readers never see a partially updated snapshot?" — Flow Traders (Day 23)
- "Design a concurrent data processing framework that distributes statistical computations across threads. How do you aggregate partial results (e.g., running mean, variance) without a global lock?" — AQR Capital Management (Day 19-20)
- "Implement a thread-safe result cache for expensive quantitative computations. How do you handle cache stampedes when multiple threads request the same uncached result simultaneously?" — AQR Capital Management (Day 23)
- "Design a concurrent event-driven order router that dispatches orders to different venues based on real-time market conditions. How do you update routing rules without blocking the order flow?" — QRT (Day 19-22)
- "Implement a lock-free concurrent data structure for tracking live order state across multiple threads. How do you handle state transitions (new -> filled -> cancelled) atomically?" — QRT (Day 22-23)
- "Build a thread pool optimized for event-driven processing where tasks arrive in bursts. How do you minimize latency during bursts while avoiding CPU waste during quiet periods?" — QRT (Day 19)
- "Build a thread-safe hash map (ConcurrentHashMap). Compare coarse locking vs lock striping vs lock-free, and the throughput tradeoff." — Databricks (Day 23)
- "Implement a multithreaded event logger that flushes a queue to disk from many worker threads. Handle back-pressure." — Databricks (Day 25)
- "You wrote a working LRU cache. Now make it thread-safe and reason about behavior under partial failure." — Confluent (Day 23)
- "Implement a thread-safe cache with an eviction policy." — Rippling (Day 23)
- "Solve it cleanly with the standard library first — then re-implement the data structure from scratch and make it concurrent, defending every locking choice (global lock vs per-key vs optimistic)." — Anthropic (Day 23)
- "Implement the producer–consumer problem, then debug a broken version the interviewer hands you." — Rubrik (Day 20)
- "Design a thread-safe multi-layer cache with concurrent multi-threaded access and a pluggable eviction policy." — Rubrik (Day 23)

## From reported interview experiences (2024–2026)

_Sourced from Medium interview write-ups; each item carries an `↳ Src:` link. Databricks and Optiver both run the signature "build a component, then harden it mid-interview" pattern; DE Shaw asks the thread-pool-for-request-bursts scenario. (HRT/IMC concurrency depth is off-Medium and is left unlinked.)_

- "In big shopping websites like Amazon and Flipkart a lot of requests are sent every moment; a general synchronous approach (a queue) would take too long to process every order — what is the solution?" — DE Shaw (Day 19)
  - ↳ Src: [How I got Internship 2021 at DE Shaw](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
  - ↳ Answer they wanted: a thread pool (candidate cited an open-source implementation).
- "Build a request rate limiter over a 300-second (5-minute) sliding window: maintain a deque recording the request count for each recent second, evict entries older than 300s, and compute average access rate = total counts / 300." — Databricks (Day 21)
  - ↳ Src: [Just finished the Databricks interview — sharing the questions](https://medium.com/@caoxinyi945/just-finished-the-interview-for-databricks-share-the-interview-questions-2593ee2b863b)
  - ↳ Twist (memory): optimize memory when requests are sparse over a large time span — don't keep a bucket per empty second.
  - ↳ Twist (distribute): make it a global frequency counter across a fleet of distributed machines, not one process. Canonical Databricks progression: build it → make it memory-efficient → make it distributed.
- "Design a high-concurrency, in-memory key-value store that mirrors the operational integrity of production systems like Redis or RocksDB (ACID transactions, snapshot isolation, time-travel reads)." — Databricks (Day 23)
  - ↳ Src: [Transactional-Style Key-Value Stores: Time-Travel and Concurrency](https://dilipkumar.medium.com/design-and-implement-transactional-style-key-value-stores-a-deep-dive-into-time-travel-and-2c12a1d18eb3)
  - ↳ Twist: survive a crash → add a Write-Ahead Log (WAL); make it thread-safe → `std::shared_mutex` reader-writer locking (readers don't block writers); distribute it → consistent hashing + sharding + CAP.
  - ↳ Note: the article is not author-labeled as Databricks — attribution is inferred from its 1:1 match to Databricks' durable-KV / snapshot-iterator machine-coding round (flagged honestly).
- "Implement a class to manage trade products (properties + parameters) with self-selected data structures — then, mid-interview, make it thread-safe and optimize it." — Optiver (Day 23)
  - ↳ Src: [My CDC intern story, a sLow prep event](https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5)
  - ↳ Twist: candidate started with STL maps; multithreading (thread safety + optimization) was introduced as a mid-interview constraint. A related Optiver loop instead handed "templates of functions to implement as if executed by threads," then discussed the code's shortcomings. ([The Grind to Internship](https://medium.com/@Abhijeet_13/the-grind-to-internship-2722f527a560))
- "Write a rate limiter (live coding)." — Stripe (Day 21)
  - ↳ Src: [Stripe Backend Engineer — Checkout if you crack this role](https://medium.com/career-drill/stripe-backend-engineer-checkout-if-you-crack-this-role-e0da6be325c3)
  - ↳ Lesson: the candidate forgot Redis integration and used a "hacky global var" — for a shared, restart-safe limiter the interviewer expects a real backing store, not process-local state.

- "Build a concurrent job/task scheduler: submit tasks with execution times or fixed intervals, configurable worker-thread pool; must be demoable, thread-safe, and cover all edge cases." — Uber (Day 19)
- "Design a thread-safe rate limiter." — Uber (Day 21)
  - ↳ Twist: push to the distributed case (Redis-backed counter, sharding users across nodes) and lock granularity — lock the whole store vs lock-slice a portion.
- "Prevent double-booking of the same driver by two concurrent riders." — Uber
  - ↳ Twist: the check-then-act race — distributed locks vs optimistic concurrency control.
- "How would you handle concurrent updates to a user's balance?" — Stripe
  - ↳ Twist: SELECT ... FOR UPDATE (pessimistic) vs optimistic version-column locking; reason about write-skew, the isolation level needed, and lock-ordering to avoid deadlock on multi-account transfers.
- "Design a component for handling idempotency keys under concurrent in-flight retries." — Stripe
  - ↳ Twist: the hard case is a retry that arrives before the first request has written its idempotency record.
- "Implement a thread-safe LRU cache with a TTL mechanism." — Databricks (Day 23)
  - ↳ Twist: thread-safety during TTL eviction; locking strategy and behavior under high load.
- "Design a multi-threaded synchronous log writer: many threads append to one disk log file concurrently." — Databricks (Day 25)
  - ↳ Twist: race conditions, log-order consistency, WAL-style crash recovery (the recurring 'log appender').
- "Implement a thread pool: producer threads enqueue work, consumer threads wait and pick up the next item." — Databricks (Day 19)
  - ↳ Twist: must use locks + condition variables; discuss deadlock / lock-ordering when holding multiple locks.
- "Design a thread-safe BufferedDiskWriter with a background flush thread." — Databricks (Day 25)
  - ↳ Twist: buffer writes, flush on a background thread, handle shutdown/flush ordering and concurrent appenders safely.
- "Implement a rate limiter over a 300-second sliding window (deque of timestamps)." — Databricks (Day 21)
  - ↳ Twist: optimize memory for sparse requests over a large window, then distribute it to track global frequency across machines.
- "Design a thread-safe stock-inventory for a brokerage service (live pair-programming)." — Optiver (Day 23)
