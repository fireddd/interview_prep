# Recall — Week 3: Atomics and the Memory Model

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week3_atomics_memory_model`.

## Day 17 — Rate Limiter (Token Bucket vs Sliding Window)
- Q: How does a token bucket work, and what does it bound?
  A: A bucket holds up to `capacity` tokens; each request removes one to proceed,
     denied if empty. Tokens drip back at refill_per_sec. A full bucket can be spent
     at once, so it permits a BURST up to capacity, but over any long stretch it
     bounds the AVERAGE rate to the refill rate.

- Q: Why can't a refilling token bucket use a lone `atomic<int> tokens; fetch_sub(1)`?
  A: The refill is a COMPOUND read-modify-write of TWO values: it reads both the
     token count AND the last-refill timestamp, computes tokens earned from elapsed
     time, then writes both back together. A lone atomic protects only the count —
     two threads can refill against the SAME stale timestamp and mint tokens twice
     ("double refill"), blowing the cap. Use a mutex around the pair, or CAS a
     packed 64-bit {count,timestamp} word.

- Q: How does a sliding window limiter work, and how is it stricter than a token bucket?
  A: Keep a deque of the last N grant timestamps. On each request, evict every
     timestamp older than `window`, then admit only if fewer than `limit` remain.
     It bounds the count within ANY window of that width — it never lets a burst
     exceed limit per window, unlike the token bucket which allows a one-time
     burst. The cost is memory: one timestamp per in-window grant.

- Q: Leaky bucket vs token bucket — when each?
  A: A leaky bucket drains (serves) at a CONSTANT output rate regardless of bursty
     input, smoothing traffic (excess overflows). A token bucket lets tokens
     accumulate up to capacity while idle, permitting a burst then falling back to
     the average. Leaky = shape to a constant rate (smoothing egress); token =
     bound the average but tolerate bursts (API quotas).

## Day 18 — The Thread-Safe Singleton
- Q: Why is the naive `if (!p) p = new T();` lazy singleton broken?
  A: If two threads run `if (!p)` at once, both see null, both `new T()` → two
     instances and a leak (a data race on p). Wrapping the whole thing in a mutex
     fixes correctness but pays a lock on every call forever, even after init is
     done.

- Q: What is the Meyers singleton, and what does C++11 guarantee about it?
  A: A function-local `static` (`static T instance; return instance;`). Since C++11
     the standard guarantees its initialization runs exactly once and is
     thread-safe: the first thread constructs, concurrent arrivals BLOCK until it
     finishes, then all see the finished object. The compiler emits the guard
     variable and the happens-before edge for you — the idiomatic answer.

- Q: In correct atomic DCLP, which memory orders go on which operations, and what edge do they create?
  A: Fast path: an ACQUIRE load of ptr_. If null, take the mutex, RELAXED re-load
     under the lock (the "double check"), construct fully, then RELEASE-store the
     pointer. The release store synchronizes-with the acquire load, so whoever sees
     non-null also sees the fully-built object — never a half-constructed one.

- Q: Why is classic plain-pointer DCLP undefined behavior — give both defects?
  A: (A) DATA RACE: the unlocked fast-path read of p races the write to p (one is a
     write, unordered) — UB; the mutex doesn't help the reader who never takes it.
     (B) REORDERING: `p = new T()` is allocate → construct → store address; nothing
     forces the constructor's writes visible before the store to p, so a peer can
     see non-null p and dereference a not-yet-constructed object. Fix: atomic<T*>
     with release store / acquire load (or just use Meyers / call_once).

## Day 19 — Thread-Safe LRU Cache
- Q: What are the two data structures in an O(1) LRU, and what compound invariant do they share?
  A: A std::list<pair<K,V>> in recency order (front=most recent, back=eviction
     victim) and an unordered_map<K, list::iterator> for O(1) lookup. Compound
     invariant: every map iterator points at a live list node, and the set of keys
     in the map exactly equals the set in the list. Splicing to front and popping
     back are O(1) and don't invalidate other iterators.

- Q: Why must get() take the SAME exclusive lock as put(), even though it "reads"?
  A: On a hit, get() splices the node to the front — that WRITES the list's
     pointers, so it's a writer, not a reader. A read-only lock would let two get()s
     splice the same node concurrently and tear the linked list. So get() takes the
     full exclusive lock.

- Q: Why can't get() and put() use two separate locks?
  A: The invariant spans BOTH structures. With put() under lock A and get() under
     lock B, get() can observe the map after put() inserted but before it spliced
     the list — following a dangling/half-wired iterator → UB. One std::mutex, held
     for the whole body of both, is required.

- Q: How do you scale a hot LRU, and why doesn't shared_mutex help a classic one?
  A: Shard it: N independent caches, key hashed to a shard, one mutex each →
     ~N-fold less contention. Cost: recency is per-shard, so global-LRU precision
     (hit rate) drops slightly. shared_mutex doesn't help a classic LRU because
     get() moves the node to the front (a write), so "readers" need the exclusive
     lock anyway — it only helps read-mostly caches whose lookups don't reorder.

## Day 20 — Multithreaded Web Crawler (LeetCode 1242)
- Q: Why must "check visited, then insert" be a single atomic step, and how is it expressed?
  A: If you check membership under the lock, release it, then insert later, two
     threads can both see "not visited" and both enqueue the URL → double work, and
     with cycles an infinite loop. The fix is a test-and-set:
     `visited.insert(url).second` does the membership test AND insert in one
     critical section; .second is true only for the thread that first added the key
     — the one that won the right to crawl it.

- Q: Why is "stop when the frontier queue is empty" the wrong termination rule, and what is the fix?
  A: The queue can be momentarily empty while a worker is mid-fetch, about to push
     more URLs; stopping there loses most of the graph. Fix: an "outstanding work"
     counter = URLs queued OR currently being fetched. A popped-but-unfinished URL
     still counts. Finish only when the frontier is empty AND outstanding == 0.

- Q: How do idle workers behave when the frontier is momentarily empty, and how do they exit?
  A: They WAIT on a condition_variable (predicate: frontier non-empty OR all_done_)
     — they never exit on an empty frontier, since another worker may still push.
     When outstanding_ hits zero, set the done flag, notify_all, and every worker
     observes the exit condition and returns to be joined — no busy-wait, no
     detached threads.

- Q: Why is fetch() done outside the lock, and what payoff does correct coordination give?
  A: A real fetch blocks on network I/O for milliseconds; holding the mutex across
     it would serialize the whole crawl down to one thread. Get the host filter,
     test-and-set dedup, and outstanding-counter termination all right and the
     output is DETERMINISTIC — equal to a single-threaded BFS regardless of thread
     count or interleaving.

## Day 21 — Thread-Safe Async Logger
- Q: Why make logging asynchronous, and what is the producer's critical section?
  A: If every thread formats + writes to the sink while holding the mutex, the lock
     is held for the whole slow I/O and threads queue behind each other — bad on a
     latency-sensitive path. Async: log() does the smallest work under the lock —
     push one string + notify — then returns. A single background thread does the
     slow formatting/writing off the hot path.

- Q: What is the correct shutdown order, and what breaks if you get it wrong?
  A: Signal stop → DRAIN the queue → join, in that order. The worker's loop exits
     only when stopping_ is set AND the queue is empty. If you join before draining
     (worker bails the instant it sees the stop flag), the tail of the queue is
     silently dropped and your last log lines vanish.

- Q: How does the swap-batch drain reduce lock-hold time?
  A: The worker locks, swaps the ENTIRE queue into a local vector in O(1), unlocks,
     THEN writes the batch — so one lock acquisition can carry many lines (producers
     keep enqueuing meanwhile). A naive consumer locks/pops one line/unlocks per
     line. Order is preserved because the batch holds the lines FIFO.

- Q: Why is the worker thread declared LAST among the class members?
  A: run() uses every other field (queue_, mu_, cv_, stopping_, sink_). Members are
     constructed in declaration order, so the thread — which starts running run()
     immediately — must be constructed last, after all the state it touches is fully
     built.

## Day 22 — The C++ Memory Model, Deep Dive
- Q: What two forces reorder memory accesses, and why is single-threaded code immune?
  A: The COMPILER reorders reads/writes when optimizing (it only preserves
     single-thread-visible results), and the CPU reorders via store buffers and
     caches (a write can become visible to another core much later, and in a
     different order than issued). Single-threaded code never observes this — the
     illusion of in-order execution leaks only when a second thread reads the same
     memory.

- Q: Define sequenced-before, synchronizes-with, and happens-before.
  A: Sequenced-before: ordering WITHIN one thread (program order). Synchronizes-with:
     the one cross-thread edge — a release store observed by an acquire load of the
     SAME atomic. Happens-before: the transitive closure of the two — exactly the
     set of writes one thread is GUARANTEED to see from another. No happens-before
     either way + a conflicting non-atomic access = data race.

- Q: Give the memory_order menu and one correct use of each of relaxed, acquire/release, acq_rel, seq_cst.
  A: relaxed = atomicity only, no ordering of surrounding memory — a pure stats
     counter. acquire (on a load) / release (on a store) = the pairwise
     publish/consume edge — message passing. acq_rel = a read-modify-write
     (fetch_add/CAS) that must both consume a prior release and publish to a later
     acquire. seq_cst = default, a single global total order over all seq_cst ops —
     safe but slower.

- Q: Walk the happens-before argument for the release/acquire message-passing pattern.
  A: Producer: payload writes are sequenced-before `ready.store(1, release)`. The
     release store synchronizes-with the consumer's `ready.load(acquire)` that reads
     1. Consumer: that acquire load is sequenced-before the payload reads.
     Transitively, every payload write happens-before every payload read — ordered,
     not a race, and the consumer reads exactly what the producer wrote.

- Q: If you use relaxed on the flag in message passing, the flag is still atomic — so why is it a bug?
  A: relaxed makes the flag atomic (no torn read of `ready`) but creates NO
     synchronizes-with edge, so there's no happens-before between the payload writes
     and reads. A legal reordering makes the store to `ready` visible before the
     payload stores; the consumer sees ready==1 and reads stale/garbage payload.
     Two unordered accesses to non-atomic payload, one a write → data race → UB.

- Q: What does seq_cst cost on x86 vs ARM/Power, and when is downgrading to acq/rel worth it?
  A: On x86 (strong model) acquire/release loads and stores are essentially free;
     only a seq_cst STORE needs an expensive fence. On ARM/Power (weak model)
     acquire/release are genuine cheap barriers while seq_cst is pricier.
     Downgrading seq_cst → acquire/release is a real latency win when the algorithm
     needs only the pairwise edge, not a global total order.

## Day 23 — Processes and IPC
- Q: What does a thread share vs what does a process isolate, and who enforces the boundary?
  A: All threads of one process share one address space (heap, globals) — cheap
     communication, but one thread's memory bug corrupts the whole process. A
     process has its OWN private address space; two processes can't see each other's
     memory. The OS/MMU enforces the boundary in hardware — a stray write in A can't
     reach B.

- Q: What does fork() copy vs share, and what is copy-on-write?
  A: fork() makes the child a near-exact copy — same code, a copy of all memory —
     and carries open file descriptors across. Copy-on-write: parent and child
     initially share the same physical pages marked read-only; only when one side
     WRITES a page does the kernel duplicate just that page. So the child sees
     inherited values but its later changes are private.

- Q: Why does holding a mutex across fork() in a multithreaded program deadlock the child?
  A: fork() copies only the CALLING thread. If another thread held a mutex at the
     instant of fork, the child inherits it LOCKED with no thread alive to unlock it
     — the child deadlocks the moment it touches that lock (including locks inside
     malloc and stdio). Discipline: between fork() and exec() call only
     async-signal-safe functions — set up fds and exec, don't allocate/printf/lock.

- Q: Compare pipe, shared memory, and message passing for IPC.
  A: Pipe: a kernel-buffered byte stream, simplest, one copy each way — good for
     request/response or log streams. Shared memory: both processes map the same
     physical pages, NO copy (fastest, basis of low-latency ring buffers), but the
     kernel gives no synchronization — you supply your own or risk races/torn reads.
     Message passing: send a COPY, no shared mutable state — you pay a copy but
     eliminate shared-state races by construction, often deliberately preferred
     across a process boundary for fault isolation.
