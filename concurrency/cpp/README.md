# C++ Distributed Systems and Concurrency Curriculum

This module is the C++20 counterpart to the Python learning module in this repository.
It preserves the beginner-to-expert path while replacing Python-specific runtime topics with C++ equivalents.

## Build

```sh
cmake -S cpp -B cpp/build
cmake --build cpp/build
```

## Coverage

- 50 learning days, matching the Python curriculum's combined Day 8-9 producer-consumer lesson as Day 8 in C++.
- 49 exercise files, one per lesson file.
- 8 weekly capstones.
- Modern C++20 primitives: `std::thread`, RAII locks, condition variables, semaphores, latches, barriers, shared mutexes, atomics, futures, async launch policies, and distributed-system simulations.
- Notion competency coverage: concurrency from beginner through expert, plus distributed systems design topics such as CAP, partitions, idempotency, delivery semantics, quorum, leader election, distributed locking, sagas, and task queues.

## Layout

- `week1_foundations`: Foundations
- `week2_mutexes_sync`: Mutexes and Synchronization
- `week3_atomics_memory_model`: Atomics and the Memory Model
- `week4_async_futures`: Async, Futures, and Coroutines
- `week5_parallel_algorithms`: Parallel Algorithms and Processes
- `week6_advanced_lock_free`: Advanced Lock-Free Programming
- `week7_architecture_patterns`: Architecture Patterns
- `week8_distributed`: Distributed Systems
