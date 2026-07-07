# Recall — Week 7: Concurrency Architecture Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week7_architecture_patterns`.

## Day 45d — Thread-per-Core / Shared-Nothing Pipelines
- Q: In a shared-nothing thread-per-core design, which two dominant latency taxes disappear, and why?
  A: Locks vanish because no mutable state is shared, so there is nothing to
     lock; cache-coherence ping-pong vanishes because a line written by one core
     is never touched by another, so it stays in M state in that core's cache
     instead of bouncing between cores. The only residual cross-core cost is the
     SPSC ring, which is one cache line of indices and needs no CAS.

- Q: How does symbol sharding preserve per-symbol ordering "for free" across parallel book lanes?
  A: Each symbol is hashed to exactly one lane, so all of that symbol's updates
     ride a single SPSC ring in arrival order. Because a symbol never crosses
     lanes, its stream is never reordered or merged — the strategy just drains
     both per-lane rings (a lock-free scatter-gather), no merge sort or lock.

- Q: What is the difference between core PINNING (affinity) and core ISOLATION (isolcpus/nohz_full), and why do HFT boxes use both?
  A: Affinity (pthread_setaffinity_np with a single-CPU cpu_set_t) keeps YOU on
     that core. Isolation (isolcpus, nohz_full) keeps EVERYONE ELSE off it —
     cordons the core from the kernel scheduler and silences the timer tick — so
     nothing migrates onto it and steals cache or adds jitter.

- Q: In a stage pipeline, what sets throughput vs latency, and what does macOS give you instead of hard pinning?
  A: Throughput is set by the slowest stage; latency is the sum of the hops.
     macOS/Apple Silicon has no thread-to-core affinity API, so the honest
     substitutes are a high QoS class (a scheduling hint, not a guarantee) plus
     keeping thread count <= physical cores so the scheduler has no reason to migrate.

## Day 45e — The Actor Model
- Q: An actor has no mutex around its state. Why is that safe, and where did the synchronization go?
  A: Exactly one worker thread ever drains the mailbox and processes messages
     one at a time, so races on the state are structurally impossible. The
     synchronization did not vanish — it MOVED into the mailbox (a bounded MPSC
     queue), where contention is a short, uniform enqueue instead of a lock
     around every operation.

- Q: "Message passing means copying." How does a C++ actor avoid deep copies, and how do you prove it?
  A: Messages are move-only: `mailbox.push(std::move(msg))` transfers ownership
     of the heap payload (a unique_ptr, a string buffer) into the queue and then
     to the actor with zero deep copies. You prove it with a payload whose copy
     constructor increments an atomic counter and asserting the count stays 0.

- Q: How does a caller get a reply back from an actor, and why does a query double as a barrier?
  A: Ship a std::promise inside the request message; the actor fulfills it while
     it holds exclusive access, and the caller waits on the std::future. Because
     the mailbox is FIFO, every message sent before the query is processed before
     the reply — so the query acts as a barrier.

- Q: When do locks beat actors, and when do actors win?
  A: Under LOW contention a plain uncontended mutex wins — an actor pays queue +
     wakeup latency per hop that a lock would not. Under HIGH write contention
     the actor wins: throughput stays flat (writers only fight over an enqueue),
     each message is an atomic-by-construction transaction, and single-writer
     state stays cache-hot on one core.

## Day 45f — The Event Loop / Reactor Pattern
- Q: What are the three parts of a reactor, and how does it get I/O concurrency without threads?
  A: One thread + one loop, an OS readiness demultiplexer (poll/epoll/kqueue),
     and non-blocking run-to-completion handlers. Concurrency comes from the
     KERNEL watching every fd at once; your logic stays single-threaded, so no
     locks and no races. Every fd must be O_NONBLOCK and no handler may ever block.

- Q: Reactor vs proactor — state the distinction and who owns the buffer.
  A: Reactor = READINESS ("fd 7 is readable, you go read it": epoll/kqueue) — you
     still do the I/O syscall + copy and own the buffer throughout. Proactor =
     COMPLETION ("your read finished, data is already in your buffer":
     io_uring/IOCP) — the kernel does the I/O and owns the buffer until it hands
     you the result.

- Q: Under edge-triggered epoll, what bug do you write if you don't drain to EAGAIN?
  A: Edge-triggered fires ONCE on the transition to readable and never again
     until the next transition. If you read one message and return, the leftover
     bytes sit unread with no new notification, so that connection silently
     starves. You must loop reading until the fd returns EAGAIN/EWOULDBLOCK.

- Q: Why does one slow handler stall unrelated connections, and what is the fix?
  A: All handlers share the single loop thread, so a handler that burns 2ms (or
     blocks) delays every other ready fd by that long — head-of-line blocking.
     Fix: never block in a handler, and shard connections across a
     reactor-per-core so one loop's stall can't touch another core's connections.

## Day 45g — Work Stealing (Chase-Lev Deque)
- Q: Why does the deque owner take LIFO from the bottom while thieves take FIFO from the top?
  A: The owner's just-pushed task has data still hot in its L1, so LIFO keeps it
     cache-local and touches memory no other thread sees. A thief takes the
     OLDEST task from the top, which for divide-and-conquer is the LARGEST
     remaining subtree (one steal buys a lot of work) and the coldest in the
     victim's cache (cheapest to give away).

- Q: In Chase-Lev, when exactly does the owner synchronize, and how is the last-task race resolved?
  A: The owner never synchronizes EXCEPT when exactly one task remains — then the
     owner's pop and a thief's steal race for the same slot, and both CAS on
     `top`. Exactly one CAS wins and runs the task; the loser walks away empty.
     No task is ever run twice or dropped.

- Q: Why is a seq_cst fence needed in pop(), not just acquire/release?
  A: In pop the owner decrements `bottom` then reads `top`. With only acq/rel
     that load could effectively hoist above the store, so the owner sees a stale
     small top, concludes ">1 task left, this slot is mine," while a thief
     concurrently steals that same slot — both run the last task. The seq_cst
     fence forces bottom's decrement globally visible before reading top. This is
     the canonical load-buffering / "acquire-release is not enough" case.

- Q: Why must the deque slots be relaxed atomics rather than plain values?
  A: A thief SPECULATIVELY reads a slot before its CAS and discards the value if
     the CAS fails; that read can race with the owner recycling the same slot on
     a new push. With plain slots that is UB; relaxed atomic slots make the
     discarded racy read well-defined (per the C11 formalization). This is why
     Task must be small and trivially copyable.

## Day 45h — Backpressure: Block, Drop, Conflate
- Q: For the three overflow policies, who pays, and give the right use case for each.
  A: BLOCK/spin — the PRODUCER pays; loss-free, pressure propagates upstream;
     right for order flow and journals. DROP-NEWEST (reject) — the NEW message
     pays; keeps oldest data; right when late entries are worthless. DROP-OLDEST
     (overwrite) — the OLD message pays, like a flight recorder; right for
     telemetry where the newest sample matters most.

- Q: Why is market data conflated rather than queued, and what data structure implements it?
  A: Quotes are STATE, not a log: if AAPL ticked 5 times while the consumer was
     busy, it needs only the LATEST. So keep one slot per symbol holding the
     newest quote plus a dirty flag, and a small pending ring of which symbols
     are dirty. A 1000-update burst on one symbol collapses to 1000 slot writes
     but at most ONE pending entry; memory is O(symbols), nothing important is lost.

- Q: Why a seqlock per slot instead of a per-slot mutex, and how does a reader detect a torn read?
  A: A seqlock is writer-priority — the feed thread (which may be the exchange)
     never waits for a slow reader; readers retry instead. The version counter is
     odd while a writer is inside; a reader snapshots version, reads the data,
     re-reads version, and retries if the version changed or was odd (torn).

- Q: Why must the consumer clear the dirty flag BEFORE reading the slot, and why seq_cst?
  A: Clear-then-read means an update racing with the read simply re-marks dirty
     and re-queues the symbol, so freshness is never lost. Read-then-clear would
     open a window where a newer quote is silently missed. seq_cst on the version
     store, dirty CAS, clear, and first version load puts all four in one total
     order that guarantees a non-requeued update can never be missed —
     acquire/release alone is not enough.
