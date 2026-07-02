# week7_architecture_patterns

## Why this week has no `content/` or `exercises/`

The C++ concurrency curriculum is a **50-day** program. In the current day numbering the standalone lessons run straight from week6 (lock-free, days 41–45) into week8 (distributed, days 46–50) — **week7 has no dedicated lesson or exercise days**. Architecture patterns are not taught as isolated day files; they are **applied across weeks 4–8**, where you already build the primitives they are made of:

- **Week 4 (async/futures)** — message passing, promise/future handoff, mailboxes.
- **Week 5 (parallel algorithms)** — data vs pipeline parallelism, sharding, dynamic load balancing.
- **Week 6 (advanced lock-free)** — SPSC/MPMC ring buffers, sequence barriers, work-stealing deques, cache-line padding.
- **Week 8 (distributed)** — scaling the same patterns across processes/nodes.

Because there is no standalone lesson track for week7, this folder intentionally contains **only `interview_questions.md`** (no `content/`, `exercises/`, or `capstone/`). This is expected, not missing content.

## Patterns the interview questions cover

- **Reactor / Proactor** — `epoll`-driven run-to-completion event loops vs `io_uring`/IOCP completion-based I/O; reactor-per-core scaling; edge- vs level-triggered.
- **Actor model** — per-actor mailbox + serial worker, message ownership via `std::move`, bounded mailboxes and backpressure, actor isolation vs shared-state locking.
- **Thread-per-core / shared-nothing** — Seastar-style per-core state partitioning, core pinning and NUMA locality, polling vs futex wakeups, scatter-gather across shards.
- **SPSC & MPMC queues** — lock-free ring buffers, acquire/release index publication, false sharing and `alignas`, Vyukov bounded MPMC with per-slot sequence numbers, wait-free vs lock-free.
- **LMAX Disruptor / ring buffer with sequence barriers** — claim/commit protocol, single-writer principle, multi-producer publication, consumer dependency graphs, wait strategies, batching, cache-line padding.
- **Pipeline parallelism** — stage-per-thread with SPSC handoff, bottleneck stage sizing, ordering preservation under fan-out/fan-in, pipeline vs data parallelism.
- **Work-stealing schedulers** — per-worker Chase–Lev deques, LIFO-local / FIFO-steal, the pop/steal CAS race, victim selection and idle parking, dynamic load balancing.
- **HFT composition** — NIC-to-order-out architecture, kernel bypass, allocation-free/lock-free steady state, single-writer busy-spin ring buffers on the critical path, multicast fan-out for journaller/risk/gateway, tick-to-trade measurement with `rdtsc`.
