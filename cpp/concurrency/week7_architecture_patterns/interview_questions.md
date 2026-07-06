# Interview Questions — week7_architecture_patterns

_Concurrency curriculum (C++). Firm-attributed questions for this phase, focused on concurrency ARCHITECTURE PATTERNS. This week now has standalone lessons: day 45d (thread-per-core / shared-nothing pipelines), 45e (actor model), 45f (event loop / reactor), 45g (work stealing / Chase–Lev), 45h (backpressure & conflation), plus a capstone market-data pipeline with a latency histogram. Week references in the questions below point at where the underlying primitive was first taught (weeks 2–6); the pattern itself is built in the corresponding 45x lesson. Kernel-bypass, NUMA, and SIMD follow-ups are taught hands-on in `cpp/lowlatency_systems/`. Coverage: reactor/proactor, actor model, thread-per-core / shared-nothing, SPSC & MPMC queues, LMAX Disruptor / ring buffers with sequence barriers, pipeline parallelism, work-stealing schedulers, and how HFT systems compose them._

## Reactor / Proactor

- "Contrast the reactor and proactor patterns. Which does `epoll` implement and which does Windows IOCP / `io_uring` with completion events implement, and how does that change where you allocate the read buffer?" — Jane Street (Week 5)
- "Design a single-threaded reactor event loop for a market-data gateway: `epoll_wait` → demultiplex → dispatch handlers. Where do you put non-blocking parsing so one slow handler can't stall the whole loop, and how do you keep handlers run-to-completion?" — Jump Trading (Week 5)
- "You have one reactor thread saturating a core at 100% but latency is spiking. How do you scale out — reactor-per-core with `SO_REUSEPORT`, or a single acceptor fanning connections to worker reactors? Trade-offs of each." — Citadel (Week 5)
- "In a proactor built on `io_uring`, who owns the buffer between submission and completion? Explain the lifetime hazard if you free or reuse it before the CQE arrives, and how you'd pin it." — HRT (Week 5)
- "Why is a reactor's edge-triggered mode (`EPOLLET`) faster but easier to get wrong than level-triggered? Show the drain-until-EAGAIN loop you must write and the starvation bug if you don't." — Optiver (Week 5)

## Actor Model

- "Implement a minimal actor: a mailbox (bounded MPSC queue) plus a single worker that processes messages serially. Why does per-actor serial execution let you drop the internal mutex, and where did the synchronization actually go?" — Jane Street (Week 2, 4)
- "In an actor system, message passing replaces shared memory. In C++ that message is a `std::variant` / tagged struct moved into the mailbox. How do you avoid a deep copy per send, and what ownership does `std::move` into the queue transfer?" — Two Sigma (Week 4)
- "Your actor's mailbox is unbounded and memory climbs under a fast producer. How do you add backpressure without deadlocking two actors that send to each other? Discuss bounded mailboxes, block-vs-drop, and credit-based flow control." — Squarepoint Capital (Week 2, 4)
- "Compare the actor model against a shared-state design guarded by locks for an order-management system. What does actor isolation buy you for reasoning about races, and what does it cost in latency per hop?" — Citadel (Week 4)
- "How do you keep an actor's messages ordered and its state on one core to stay cache-hot? Tie this to pinning the worker thread and NUMA-local mailbox allocation." — HRT (Week 6)

## Thread-per-core / Shared-nothing

- "Explain the thread-per-core / shared-nothing architecture (Seastar-style). Why does partitioning state per core and forbidding cross-core shared writes eliminate cache-coherence traffic, and how do cores communicate instead?" — Jump Trading (Week 6)
- "You pin one thread per physical core with `pthread_setaffinity_np` and shard instruments by hash. A message arrives for a shard owned by another core — how do you route it without a lock? (SPSC message queue between cores.)" — Flow Traders (Week 4, 6)
- "In a shared-nothing design, how do you handle a query that must aggregate across all shards? Contrast scatter-gather over per-core queues vs taking a global lock, and where the latency goes." — QRT (Week 6)
- "Why does thread-per-core prefer polling (busy-wait on the queue) over condition-variable wakeups for the hot path? At what utilization does burning a core on `spin` beat a `futex` wake, and what's the power/latency trade?" — Graviton (Week 3, 6)
- "You disabled hyperthreading and pinned threads to isolated cores (`isolcpus`, `nohz_full`). Explain each kernel knob and why an HFT shared-nothing box wants the OS scheduler and timer ticks off the trading cores." — Headlands Technologies (Week 6)

## SPSC & MPMC Queues

- "Implement a lock-free SPSC ring buffer. Why can a single producer and single consumer synchronize with just two atomic indices and `memory_order_acquire`/`release` — no CAS? Show the head/tail publication order." — HRT (Week 3, 6)
- "In your SPSC queue, the producer's write index and the consumer's read index sit on the same cache line and throughput collapses. Diagnose the false sharing and fix it with `alignas(std::hardware_destructive_interference_size)`." — Quadeye (Week 3)
- "Turn your SPSC queue into MPMC. Which index now needs a CAS loop, and how do per-slot sequence numbers (Vyukov's bounded MPMC queue) let you avoid ABA and detect a full/empty slot without a global lock?" — Citadel (Week 6)
- "Compare a mutex-guarded `std::queue` against a lock-free MPMC queue for a market-data fan-out. At what message rate does lock contention justify the lock-free complexity, and how do you measure the crossover?" — Graviton (Week 2, 6)
- "Why is a bounded ring buffer preferred over an unbounded linked queue on the hot path? Discuss allocation-free steady state, cache locality of contiguous slots, and how you handle a full queue (block, drop, or overwrite)." — Optiver (Week 6)
- "Prove your SPSC enqueue/dequeue are wait-free for the producer and consumer respectively. What does wait-free guarantee here that lock-free would not?" — Five Rings Capital (Week 6)

## LMAX Disruptor / Ring Buffer with Sequence Barriers

- "Explain the LMAX Disruptor. Why does a single pre-allocated ring buffer with a monotonically increasing sequence beat a linked-list queue — cover mechanical sympathy, no per-item allocation, and predictable striding." — Jane Street (Week 6)
- "Walk through the Disruptor's claim/commit protocol: a producer claims the next sequence, writes the slot, then publishes by advancing the cursor. Why must publication use a release store, and why can't a consumer read past the published cursor?" — Jump Trading (Week 3, 6)
- "How do sequence barriers let multiple consumers form a dependency graph (e.g., journaller and replicator must run before the business-logic consumer) without locks? Describe how a downstream consumer waits on the min sequence of its dependencies." — Two Sigma (Week 6)
- "The Disruptor's single-writer principle means one producer owns the cursor. How does the multi-producer variant claim slots without a lock, and what extra `availableBuffer` / published-flag array is needed so consumers don't read a half-written slot?" — HRT (Week 6)
- "Why does the Disruptor pad the cursor and each sequence to a full cache line? Show the false-sharing failure if you don't, and relate it to `hardware_destructive_interference_size`." — Quadeye (Week 3, 6)
- "Compare Disruptor wait strategies — busy-spin, yielding, blocking (with a condition variable). For an HFT order path vs a batch risk pipeline, which do you choose and what's the latency/CPU trade?" — Akuna Capital (Week 6)
- "The Disruptor lets a consumer batch: on wakeup it processes everything up to the published sequence. Why does this batching improve throughput under load without hurting tail latency, and how does it amortize the cross-thread sync cost?" — DRW (Week 6)

## Pipeline Parallelism

- "Design a market-data processing pipeline: parse → normalize → risk-check → publish, one stage per thread connected by SPSC queues. How do you size each stage so the slowest stage doesn't back-pressure the whole line, and where do you measure the bottleneck?" — Flow Traders (Week 4, 6)
- "In a staged pipeline, throughput is bounded by the slowest stage but latency is the sum of all stages. When do you split a hot stage across parallel workers (fan-out/fan-in) vs keep it serial to preserve ordering?" — QRT (Week 5, 6)
- "Your pipeline must preserve per-symbol ordering but you parallelized a stage. How do you shard by symbol so each symbol stays on one lane, and re-merge without a global sort?" — Squarepoint Capital (Week 5, 6)
- "Compare pipeline parallelism against data parallelism for the same feed handler. When does keeping data cache-hot in one core (pipeline) beat splitting the array across cores (data-parallel)?" — Jump Trading (Week 5)
- "How does a bounded queue between two pipeline stages provide natural backpressure? Trace what happens end-to-end when the publish stage stalls on a slow socket." — SIG (Week 2, 6)

## Work-stealing Schedulers

- "Explain a work-stealing scheduler with per-worker deques. Why does the owner push/pop from one end (LIFO, cache-hot) while thieves steal from the other end (FIFO), and how does the Chase–Lev deque make both lock-free?" — Jane Street (Week 6)
- "Why is LIFO-local / FIFO-steal good for cache locality and good for divide-and-conquer parallelism? Relate it to how a recently spawned task's data is still in L1." — Two Sigma (Week 5, 6)
- "In the Chase–Lev deque, describe the race between the owner's `pop` and a thief's `steal` when only one item remains. How does the CAS on the top index arbitrate so exactly one wins?" — HRT (Week 6)
- "Compare a work-stealing thread pool against a single shared-queue thread pool for many short tasks. Where does the shared queue become a contention bottleneck, and how does stealing distribute load without a central dispatcher?" — Citadel (Week 6)
- "When a worker's deque is empty it must find a victim. Random victim selection vs scanning — how do you avoid a thundering herd of thieves all hammering one busy worker, and how do you park idle workers without missing new work?" — Point72 (Week 6)
- "Your parallel `for` over a large dataset has uneven per-element cost, so static chunking leaves some cores idle. How does work stealing rebalance dynamically, and what chunk/grain size stops steal overhead from dominating?" — AQR Capital Management (Week 5)

## Backpressure & Conflation (Day 45h)

- "Your feed handler produces 2M updates/s in bursts; the strategy consumes 50k/s. The queue between them is bounded. Walk me through block vs drop-newest vs drop-oldest vs conflate, and pick one for quotes and one for fills." — Optiver (Day 45h)
- "Implement a conflating quote queue: per-symbol latest-value slot plus a queue of dirty symbols. How do you guarantee a symbol appears in the pending queue at most once, and why must the consumer clear the dirty flag BEFORE reading the slot?" — HRT (Day 45h)
- "Why is a seqlock the right primitive for the per-symbol slot rather than a mutex or an atomic exchange of a pointer? Who is prioritized, and what does the reader do on a torn read?" — Jump Trading (Day 45h)
- "Your pipeline blocks on full queues and the exchange feed doesn't slow down. Where does the data actually get lost, and why is that worse than an explicit drop counter?" — Jane Street (Day 45h; kernel socket buffer overflows silently)
- "State the conservation law for each overflow policy (e.g., accepted + rejected == offered; consumed + overwritten == accepted) and how you'd assert them in a test." — Five Rings Capital (Day 45h)

## Composing Patterns in HFT Systems

- "Design the end-to-end architecture of a low-latency trading system from NIC to order-out. Where do you place kernel-bypass (DPDK/Solarflare), a reactor or busy-poll ingress, a Disruptor/ring buffer for handoff, and shared-nothing per-core strategy logic?" — Jane Street (Week 6)
- "Your tick-to-trade path must be allocation-free and lock-free in steady state. Enumerate the concrete techniques: pre-allocated ring buffers, object pools, `alignas` padding, busy-poll instead of `futex`, and pinned cores. Justify each with its latency source." — HRT (Week 3, 6)
- "Why do HFT systems prefer a single-writer, busy-spinning ring buffer over an MPMC lock-free queue on the critical path even though MPMC is more general? Discuss determinism, tail latency, and the cost of CAS contention." — Optiver (Week 6)
- "Explain mechanical sympathy in the context of the Disruptor and thread-per-core: name three CPU-architecture facts (cache line size, prefetcher stride, false sharing) that directly shaped these designs and how ignoring each hurts." — Headlands Technologies (Week 3, 6)
- "You must journal every order for audit and also feed a risk engine and an exchange gateway from the same event stream. How do multicast consumers off one ring buffer (Disruptor-style) give you this fan-out without copying the event N times?" — Virtu (Week 6)
- "Trace a full request through your architecture and identify every place a thread hop or queue adds latency. How would you measure tick-to-trade with `rdtsc` timestamps at each stage, and which hop would you attack first?" — DRW (Week 6)
- "From first principles, argue when a busy-polling shared-nothing design is worse than a blocking reactor. Consider core count, message rate, power budget, and colocation constraints — not every system should burn cores." — Five Rings Capital (Week 6)
