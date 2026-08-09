# Interview Questions — week3_atomics_memory_model

_Concurrency curriculum (C++ track). Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question. Emphasis on modern C++ concurrency: `std::atomic`, `std::memory_order`, happens-before, and thread-safe data structures._

- "Design a token-bucket rate limiter for an order gateway. Would you protect the refill accounting with a mutex or an atomic, and what's the invariant?" — Jane Street (Day 17)
- "Implement a rate limiter with an atomic counter. Why is `fetch_sub` on the token count not enough — where does the time-based refill break atomicity?" — HRT (Day 17)
- "What's a leaky bucket vs a token bucket? Which one bounds burst rate and which bounds average rate?" — Common across firms (Day 17)
- "Implement a thread-safe singleton in C++. Why is a function-local static the idiomatic answer post-C++11, and what guarantee does the standard give you?" — Optiver/IMC (Day 18)
- "Show the classic double-checked locking bug. Why is it a data race even though the null check 'looks' safe, and how do `std::call_once`/`std::once_flag` fix it?" — Citadel (Day 18)
- "Two threads race to initialize a singleton with `std::call_once`. Explain the happens-before edge that guarantees the second thread sees a fully constructed object." — Jump Trading (Day 18)
- "Design a thread-safe LRU cache. You have an `unordered_map` plus an intrusive list — why can't you protect them with two separate locks?" — Two Sigma (Day 19)
- "Your LRU cache uses a single mutex and read latency is too high on the hot path. When does `std::shared_mutex` help, and when does the writer starvation / reader-lock overhead make it worse?" — Citadel (Day 19)
- "Explain the compound invariant in an LRU cache. What corrupts if a `get()` updates recency without holding the lock that `put()` uses?" — QRT (Day 19)
- "Design a multithreaded web crawler. How do you synchronize the frontier queue and the visited set, and why does checking 'visited' and adding to it need to be one atomic step?" — WorldQuant (Day 20)
- "Your crawler's worker pool never terminates. How do you detect 'all work done' when the frontier is momentarily empty but tasks are still in flight?" — Squarepoint Capital (Day 20)
- "Design a thread-safe logger for a low-latency path. How do you keep the producer's `log()` call off the critical section — single-writer queue, batching, or lock-free handoff?" — Optiver/IMC (Day 21)
- "Your async logger drops the last messages on shutdown. Walk through the shutdown ordering that guarantees every enqueued line is flushed before threads join." — DRW (Day 21)
- "A logging hot path shows lock contention under load. How do you reduce time under the mutex without reordering log lines?" — Headlands Technologies (Day 21)
- "Explain the C++ memory model. What does 'a data race is undefined behavior' actually let the compiler and CPU do to your code?" — Jane Street (Day 22)
- "Distinguish sequenced-before, happens-before, and synchronizes-with. Which relation does a release-store / acquire-load pair establish?" — Jump Trading (Day 22)
- "Compare `memory_order_relaxed`, `acquire`, `release`, `acq_rel`, and `seq_cst`. Give a concrete use where relaxed is correct and one where it silently breaks." — Citadel (Day 22)
- "Implement a lock-free flag handoff between a producer and consumer. Why is `relaxed` enough for a statistics counter but you need `release`/`acquire` to publish a payload pointer?" — HRT (Day 22)
- "What is `seq_cst` costing you on x86 vs ARM? When is downgrading to acquire/release a real latency win rather than premature optimization?" — QRT (Day 22)
- "Prove why relaxed atomics don't give you mutual exclusion. Show an interleaving where two relaxed increments still race conceptually — or explain why increments are safe but the surrounding reads aren't." — DE Shaw (Day 22)
- "From first principles, define happens-before and show that without a synchronizes-with edge, one thread's write is not guaranteed visible to another even if it 'ran first' in wall-clock time." — Five Rings Capital (Day 22)
- "Compare processes and threads for isolating a market-data receiver from a strategy engine. What does process isolation buy you that a thread boundary doesn't?" — NK Securities (Day 23)
- "Compare pipes, shared memory, and message passing for IPC between two trading processes. What are the latency and synchronization trade-offs of shared memory vs a pipe?" — Flow Traders (Day 23)
- "Explain fork/exec. What is shared and what is copied after `fork()`, and how does that interact with locks held at fork time?" — Tower Research (Day 23)
- "Message passing vs shared state: when would you deliberately choose copying data over a lock-free shared structure between processes?" — AQR Capital Management (Day 23)

## `volatile` vs `std::atomic` (Day 22b)

- "Why is `volatile` not enough for thread safety?" — asked everywhere (Day 22b) — *no atomicity (`++x` is load-add-store), no ordering (it emits no fence), and coherence was never the problem; it only stops the compiler caching the value in a register*
- "Isn't C++ `volatile` the same as Java's?" — HRT (Day 22b) — *no; Java's `volatile` is roughly `std::atomic<T>` with `memory_order_seq_cst`, fences included. Same word, different contract, no diagnostic.*
- "A colleague publishes a payload with a `volatile bool ready` flag. It passes every test on your x86 dev box. What do you tell them?" — Jane Street (Day 22b) — *x86 TSO gives ordinary loads/stores acquire/release for free, so the bug is invisible there and appears on ARM; it is UB regardless, and the compiler may reorder the plain payload stores*
- "Does `volatile` prevent the value being read from cache?" — Citadel (Day 22b) — *no; MESI is hardware and always on. The myth conflates register caching with cache coherence.*
- "When is `volatile` the correct keyword?" — Jump Trading (Day 22b) — *MMIO device registers, `volatile sig_atomic_t` in signal handlers, locals live across `setjmp`/`longjmp`*
- "What does `asm volatile(\"\" ::: \"memory\")` do, and how does it differ from `volatile` on an object and from `mfence`?" — Optiver/IMC (Day 22b) — *compiler barrier only; emits no instruction and no CPU fence*
- "Why did C++20 deprecate `++x` on a volatile?" — DRW (Day 22b) — *P1152: the compound form reads as one indivisible operation and is not one*
- "`std::atomic<T>` for a 40-byte struct — is it lock-free?" — Two Sigma (Day 22b) — *no; check `is_always_lock_free`, it silently takes a mutex*
