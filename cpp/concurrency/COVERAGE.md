# C++ Coverage Manifest

Source checked against:
- Python module under `python/content`, `python/exercises`, and `python/capstone`.
- Temporal Notion page: `Distributed Systems & Concurrency`, which asks candidates to assess distributed-systems and concurrency experience ranges.

## Day Mapping

| Day | C++ file | Coverage focus |
| --- | --- | --- |
| 1 | `week1_foundations/content/day_01_concurrency_fundamentals.cpp` | Concurrency Fundamentals: concurrency vs parallelism, processes vs threads, context switching |
| 2 | `week1_foundations/content/day_02_threading_basics.cpp` | Threading Basics: std::thread lifecycle, join vs detach, hardware_concurrency |
| 3 | `week1_foundations/content/day_03_mutex_locks.cpp` | Mutex Locks: std::mutex, std::lock_guard, std::unique_lock |
| 4 | `week1_foundations/content/day_04_recursive_mutex_granularity.cpp` | Recursive Mutex and Lock Granularity: std::recursive_mutex as C++'s RLock equivalent, coarse vs fine-grained locking, lock striping |
| 5 | `week1_foundations/content/day_05_condition_variables.cpp` | Condition Variables: std::condition_variable, predicate waits, spurious wakeups |
| 6 | `week1_foundations/content/day_06_semaphores_latches_barriers.cpp` | Semaphores, Latches, and Barriers: std::counting_semaphore, std::binary_semaphore, std::latch |
| 7 | `week1_foundations/content/day_07_deadlocks.cpp` | Deadlocks: Coffman conditions, lock ordering, std::scoped_lock for deadlock-free multi-lock acquisition |
| 8 | `week2_mutexes_sync/content/day_08_producer_consumer.cpp` | Producer-Consumer Problem: bounded buffers, blocking queues, backpressure |
| 9 | `week2_mutexes_sync/content/day_09_producer_consumer_advanced.cpp` | Producer-Consumer Advanced: multiple producers and consumers, close semantics, poison-pill alternatives |
| 10 | `week2_mutexes_sync/content/day_10_readers_writers.cpp` | Readers-Writers Problem: std::shared_mutex, std::shared_lock, exclusive writers |
| 11 | `week2_mutexes_sync/content/day_11_dining_philosophers.cpp` | Dining Philosophers: resource ordering, std::scoped_lock, deadlock prevention |
| 12 | `week2_mutexes_sync/content/day_12_print_in_order.cpp` | Print In Order: ordering constraints, condition variables, futures/promises |
| 13 | `week2_mutexes_sync/content/day_13_fizzbuzz_multithreaded.cpp` | FizzBuzz Multithreaded: multi-condition coordination, turn-taking, notify_all |
| 14 | `week2_mutexes_sync/content/day_14_zero_even_odd.cpp` | Zero Even Odd: alternating threads, semaphores, condition-variable state machines |
| 15 | `week2_mutexes_sync/content/day_15_thread_pool.cpp` | Thread Pool: work queues, worker lifecycle, shutdown protocols |
| 16 | `week2_mutexes_sync/content/day_16_blocking_queue.cpp` | Blocking Queue: thread-safe queue design, close semantics, bounded capacity |
| 17 | `week3_atomics_memory_model/content/day_17_rate_limiter.cpp` | Rate Limiter: token bucket, leaky bucket, mutex-protected time accounting |
| 18 | `week3_atomics_memory_model/content/day_18_thread_safe_singleton.cpp` | Thread-Safe Singleton: function-local statics, std::call_once, std::once_flag |
| 19 | `week3_atomics_memory_model/content/day_19_thread_safe_lru_cache.cpp` | Thread-Safe LRU Cache: unordered_map plus list, mutex-protected compound invariants, eviction policies |
| 20 | `week3_atomics_memory_model/content/day_20_multithreaded_web_crawler.cpp` | Multithreaded Web Crawler: frontier queues, visited-set synchronization, worker pools |
| 21 | `week3_atomics_memory_model/content/day_21_thread_safe_logger.cpp` | Thread-Safe Logger: single-writer log queue, batched flushing, shutdown ordering |
| 22 | `week3_atomics_memory_model/content/day_22_cpp_memory_model_deep_dive.cpp` | C++ Memory Model Deep Dive: C++ replacement for Python's GIL deep dive, data races are undefined behavior, happens-before |
| 23 | `week3_atomics_memory_model/content/day_23_processes_and_ipc.cpp` | Processes and IPC: process isolation, fork/exec concepts, pipes |
| 24 | `week4_async_futures/content/day_24_cooperative_concurrency.cpp` | Cooperative Concurrency: event loops, nonblocking I/O concepts, C++20 coroutine model |
| 25 | `week4_async_futures/content/day_25_deadlock_detection.cpp` | Deadlock Detection: wait-for graphs, cycle detection, instrumenting lock acquisition |
| 26 | `week4_async_futures/content/day_26_lock_free_concepts.cpp` | Lock-Free Concepts: compare_exchange_weak/strong, CAS retry loops, progress guarantees |
| 27 | `week4_async_futures/content/day_27_futures_advanced.cpp` | Futures Advanced: std::future, std::promise, std::packaged_task |
| 28 | `week4_async_futures/content/day_28_system_design_patterns.cpp` | Concurrency Patterns for System Design: actor model, reactor/proactor, pipeline |
| 29 | `week4_async_futures/content/day_29_testing_debugging.cpp` | Testing and Debugging Concurrent Code: stress tests, deterministic schedulers, ThreadSanitizer |
| 30 | `week4_async_futures/content/day_30_capstone_review.cpp` | Review and Capstone Preparation: choosing primitives, reasoning about ownership, throughput vs latency |
| 31 | `week4_async_futures/content/day_31_async_fundamentals.cpp` | Async Fundamentals: sync vs async execution, readiness vs completion, event-loop mental model |
| 32 | `week4_async_futures/content/day_32_tasks_and_gather.cpp` | Tasks and Gather: fan-out/fan-in, collecting futures, barriers |
| 33 | `week4_async_futures/content/day_33_async_sync_primitives.cpp` | Async Synchronization Primitives: async mutex concepts, semaphores, channels |
| 34 | `week4_async_futures/content/day_34_async_patterns.cpp` | Async Patterns: timeouts, retries, circuit breakers |
| 35 | `week4_async_futures/content/day_35_async_io.cpp` | Async I/O: nonblocking sockets conceptually, completion queues, epoll/kqueue/IOCP overview |
| 36 | `week5_parallel_algorithms/content/day_36_process_basics.cpp` | Process Basics: process vs thread review, address spaces, copy-on-write concept |
| 37 | `week5_parallel_algorithms/content/day_37_ipc.cpp` | Inter-Process Communication: pipes, sockets, message queues |
| 38 | `week5_parallel_algorithms/content/day_38_parallel_pools.cpp` | Parallel Pools: CPU-bound parallelism, work partitioning, work queues |
| 39 | `week5_parallel_algorithms/content/day_39_shared_memory_advanced.cpp` | Shared Memory Advanced: cache lines, false sharing, alignment |
| 40 | `week5_parallel_algorithms/content/day_40_map_reduce.cpp` | Map Reduce: map phase, shuffle/grouping, reduce phase |
| 41 | `week6_advanced_lock_free/content/day_41_lock_free_theory.cpp` | Lock-Free Programming Theory: CAS, lock-free vs wait-free, obstruction-free |
| 42 | `week6_advanced_lock_free/content/day_42_lock_free_stack.cpp` | Lock-Free Stack: Treiber stack, compare_exchange on head, ABA hazards |
| 43 | `week6_advanced_lock_free/content/day_43_lock_free_queue.cpp` | Lock-Free Queue: Michael-Scott queue, dummy node, head/tail advancement |
| 44 | `week6_advanced_lock_free/content/day_44_atomic_patterns.cpp` | Atomic Patterns: seqlock (consistent snapshot for read-mostly market data), SPSC ring buffer, fetch_add vs CAS |
| 45 | `week6_advanced_lock_free/content/day_45_concurrent_data_structures.cpp` | Concurrent Data Structures: sharded maps, striped locks, copy-on-write |
| 45b | `week6_advanced_lock_free/content/day_45b_hazard_pointers.cpp` | Safe Memory Reclamation with Hazard Pointers: per-thread hazard slots, retire lists, safe delete-under-contention, epoch-based reclamation overview |
| 45c | `week6_advanced_lock_free/content/day_45c_bounded_mpmc_queue.cpp` | Bounded MPMC Queue: Vyukov array algorithm, per-cell sequence numbers, allocation-free/reclamation-free, alignas false-sharing padding |
| 46 | `week8_distributed/content/day_46_distributed_concepts.cpp` | Distributed Concurrency Concepts: CAP theorem, network partitions, idempotency |
| 47 | `week8_distributed/content/day_47_distributed_locking.cpp` | Distributed Locking: lease-based locks, TTL expiry, fencing tokens |
| 48 | `week8_distributed/content/day_48_leader_election.cpp` | Leader Election: bully algorithm, Raft-style term concepts, heartbeats |
| 49 | `week8_distributed/content/day_49_saga_pattern.cpp` | Saga Pattern: distributed transactions, compensating actions, orchestration vs choreography |
| 50 | `week8_distributed/content/day_50_distributed_task_queue.cpp` | Distributed Task Queue: at-least-once processing, deduplication, visibility timeouts |

## Python-Specific Translations

- Python GIL deep dive becomes C++ memory model deep dive: data races, undefined behavior, happens-before, and atomic memory ordering.
- Python `asyncio` becomes C++ async concepts: futures, promises, `std::async`, coroutine vocabulary, and async I/O ecosystem notes.
- Python multiprocessing and shared memory become C++ process/IPC concepts plus parallel algorithms and shared-memory performance topics.
- Python lock-free simulations become real `std::atomic` compare-exchange patterns where the standard library supports them.

## Competency Coverage

- Beginner: threads, races, mutexes, RAII, condition variables, semaphores, deadlock basics.
- Intermediate: classic coordination problems, blocking queues, thread pools, rate limiters, loggers, readers-writers, futures.
- Advanced: memory model, atomics, testing/debugging, async patterns, process boundaries, IPC, map-reduce.
- Expert: lock-free progress guarantees, ABA, Treiber stack, Michael-Scott queue theory, concurrent data structures, distributed locks, leader election, sagas, distributed task queues, quorum, split-brain, idempotency.
