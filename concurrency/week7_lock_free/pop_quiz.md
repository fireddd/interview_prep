# Pop Quiz — Python Concurrency, Week 7: Lock-Free

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech memory_ordering`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Memory Ordering & Barriers — `day_58_memory_ordering.py`
1. Why is "program order != execution order != visibility order"? Name the three sources of reordering.
2. Name the four memory-ordering levels from weakest to strongest, and give the one-line rule for ACQUIRE and for RELEASE.
3. What is the acquire-release (producer-consumer) handoff pattern, and what happens-before edge does it create?
4. On x86 (TSO), which single reordering is still allowed, and why is Dekker's algorithm the textbook victim of it?
5. What does C/C++ `volatile` actually do? Can you use it instead of a mutex? How does Java `volatile` differ?
6. Why do locks provide memory ordering "for free"?
7. What is the happens-before relation, and name the key rules that establish it.
8. What role does the GIL play in memory ordering, and what changes under free-threaded Python?
9. seq_cst vs acquire-release: the cost difference on x86, and when do you actually need seq_cst?

## Lock-Free Theory — `day_59_lock_free_theory.py`
1. What is compare-and-swap (CAS), and what is the "optimistic retry loop"?
2. Blocking vs lock-free vs wait-free: the progress guarantee of each, and the hierarchy.
3. What is the ABA problem, and how do tagged pointers (version counters) defeat it?
4. What does it mean for an operation to be linearizable?
5. Why does CAS under contention benefit from exponential backoff?
6. `compare_exchange_weak` vs `strong`: when do you use each?
7. When can you use `fetch_add` instead of a CAS loop?
8. What is software transactional memory (STM), its trade-off vs CAS, and why isn't it used in HFT?

## Lock-Free Stack (Treiber) — `day_60_lock_free_stack.py`
1. Walk the CAS-based push on a Treiber stack.
2. Walk the CAS-based pop.
3. Why is it lock-free, and what pathologies does it avoid vs a mutex stack?
4. Describe the ABA scenario specific to a stack pop, and the three fixes.
5. Why does Python's GC largely dodge ABA here while C/C++ does not?
6. What does exponential back-off buy you, and why won't the Treiber stack beat a locked stack under the GIL?
7. In the C++ version, why can't you `delete` the popped node immediately?
8. What memory ordering do the C++ push/pop CAS operations use, and why?

## Lock-Free Queue (Michael-Scott) — `day_61_lock_free_queue.py`
1. Why does the M&S queue keep separate head and tail pointers?
2. What is the sentinel (dummy) node for?
3. Walk the two-step enqueue commit.
4. What is the "helping" mechanism, and why is it required for lock-free progress?
5. How does dequeue work?
6. Why does the algorithm re-check `tail is self.tail.get()` before acting?
7. Where do producers and consumers contend, and when does the tail "lag"?
8. Under the GIL, why does the lock-based queue usually beat the M&S queue?

## Atomic Patterns & GIL Atomicity — `day_62_atomic_patterns.py`
1. What does "atomic under the GIL" mean, and which operations qualify?
2. Why is `x += 1` NOT atomic? Walk the lost-update race.
3. Why should you never rely on GIL-atomicity for correctness?
4. What is `queue.SimpleQueue`, and how does it differ from `queue.Queue`?
5. Explain the snapshot-and-replace pattern.
6. Why can immutable objects be shared across threads with no synchronization?
7. When is GIL-atomicity NOT enough?
8. `SimpleQueue` "trades memory for simplicity" — when is it the wrong tool?

## Concurrent Data Structures (Striping, COW, Seqlock, RCU) — `day_63_concurrent_data_structures.py`
1. Why are plain dicts/lists unsafe for compound (read-modify-write) operations even under the GIL?
2. What is lock striping, and what problem does it solve?
3. What is copy-on-write, and what is its read/write cost profile?
4. What is RCU — reader cost, writer steps, and the grace period?
5. What is a seqlock — how do readers and writers coordinate, and why are readers wait-free?
6. RCU vs seqlock: when do you pick each?
7. What is a sharded counter, and when do you use it?
8. How do you choose among RCU/COW, striping, and sharded counters?

## SPSC/MPMC Ring Buffers & the Disruptor — `day_64_spsc_ring_buffer.py`
1. What is a ring buffer, and why is it good for low latency (four reasons)?
2. Why does an SPSC ring buffer need NO locks and NO CAS?
3. Why a power-of-2 capacity, and why bounded?
4. MPSC vs MPMC: what needs CAS, and what's the performance hierarchy?
5. Name the wait strategies with their latency/CPU trade-offs; which for a matching engine vs a logging queue?
6. What are the key ideas behind the LMAX Disruptor?
7. What is false sharing, and how does cache-line padding fix it?
8. What does batching buy the consumer, and why does batch size grow under load?
9. Why is bounded better than unbounded for HFT?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Memory Ordering & Barriers
1. Three sources: (a) COMPILER reordering (moves independent loads/stores to
   cut stalls), (b) CPU out-of-order execution (reorder buffer runs later
   instructions while earlier ones wait on cache misses), (c) STORE BUFFERS
   (a core's write sits in its buffer, visible to itself but not to other
   cores until it drains). So the order you wrote, the order it executes, and
   the order other cores SEE it can all differ.
2. RELAXED < ACQUIRE < RELEASE < SEQ_CST. RELAXED = atomicity only, no
   ordering. ACQUIRE (on loads) = "nothing moves UP past it" — nothing after
   the load can be reordered before it. RELEASE (on stores) = "nothing moves
   DOWN past it" — nothing before the store can move after it.
3. Producer writes the payload, then does a RELEASE-store on a flag; consumer
   spins on an ACQUIRE-load of the flag, then reads the payload. It creates a
   happens-before edge: everything before the release is guaranteed visible to
   the acquiring thread once it sees the flag. Use the weakest ordering that's
   correct — acquire-release suffices for a handoff.
4. Only STORE→LOAD reordering (a store to one address can be delayed past a
   later load of a different address). Dekker's mutual exclusion writes
   `flag[me]=true` then reads `flag[other]`; if both stores sit in store
   buffers while both reads see stale `false`, BOTH threads enter the critical
   section. Fix: an MFENCE (store-load barrier) between the write and the read.
5. C/C++ `volatile` only stops the COMPILER from caching the variable in a
   register (every access hits memory) — it gives NO atomicity and does NOT
   prevent CPU reordering; use it for MMIO/signal handlers, NEVER for thread
   sync. So no, you cannot replace a mutex with it in C/C++. Java `volatile`
   is much stronger: visibility + acquire-release ordering + atomic
   read/write — roughly `std::atomic` with seq_cst — usable for simple flags
   (but not compound read-modify-write; use AtomicInteger for counters).
6. Lock acquire is an ACQUIRE barrier and lock release is a RELEASE barrier,
   so everything done inside a critical section is published to the next
   thread that acquires the same lock. Lock-free code has no such implicit
   barriers and must manage ordering explicitly with atomics/fences.
7. Happens-before (→) means one op's effects are guaranteed visible to
   another. Rules: (1) program order within a thread, (2) lock release →
   subsequent lock acquire, (3) release-store → matching acquire-load on the
   same location, (4) thread.start() → first stmt, and last stmt → join()
   returns, (5) transitivity (A→B, B→C ⇒ A→C). No happens-before = no
   guarantee = potential data race.
8. Each GIL acquire/release acts as a full (seq_cst) fence, so in CPython you
   essentially cannot observe reordering between Python-level statements —
   code is "accidentally" sequentially consistent. Free-threaded Python
   (3.13+, no GIL) removes that safety net, and C extensions that release the
   GIL run without it, so you must reason about real memory ordering.
9. On x86, acquire-release is FREE (TSO provides it); seq_cst needs an MFENCE
   or LOCK-prefixed instruction (~20 ns). You only need seq_cst when you
   require a single total order all threads agree on — e.g. the IRIW
   (independent reads of independent writes) case, where acquire-release lets
   two reader threads disagree on the relative order of two independent writes.

## Lock-Free Theory
1. CAS atomically reads a location, compares it to an expected value, and
   writes a new value only if they still match; on mismatch it fails and
   returns the current value. The optimistic retry loop = read current value,
   compute the new one, CAS; if it fails (someone else changed it), re-read
   and retry. This loop is the backbone of lock-free code.
2. Blocking: if the lock holder stalls, all waiters stall. Lock-free: at least
   ONE thread always makes progress system-wide (no deadlock). Wait-free:
   EVERY thread finishes in a bounded number of steps. Hierarchy:
   wait-free > lock-free > obstruction-free > blocking.
3. A value goes A→B→A between a thread's read and its CAS; the CAS sees the
   expected A and succeeds even though the world changed underneath (e.g. a
   node was freed and reused). Fix: attach a monotonic version tag so (A,v1)
   ≠ (A,v2), and CAS the {value, version} pair; the version bump makes the
   stale CAS fail.
4. It appears to take effect atomically at a single instant between its
   invocation and its response, so the concurrent history is equivalent to
   some valid sequential order that respects real-time ordering. It's the
   correctness standard for concurrent data structures.
5. Under heavy contention many threads' CAS attempts fail and retry in a
   thundering herd, burning cycles and invalidating each other's cache lines.
   Exponential backoff (with jitter) spreads retries out over time, trading a
   little wall-clock latency for far less wasted CPU and contention.
6. `weak` may fail spuriously (on LL/SC machines like ARM) but is cheaper per
   attempt — use it inside retry loops where a re-loop is free anyway.
   `strong` never fails spuriously — use it when a single attempt must be
   decisive (one-shot conditional updates).
7. When the operation is a plain atomic read-modify-write with no conditional
   logic (e.g. incrementing a counter): `fetch_add` does it in one atomic
   instruction with no compare, no retry loop. Use a CAS loop only when the
   new value depends on a condition or a non-trivial computation.
8. STM treats memory operations like DB transactions: begin, do tentative
   reads/writes, then commit — the runtime checks for conflicts and retries if
   another transaction touched the same locations. Trade-off: it's composable
   and ABA-free and easier to program than raw CAS, but has much higher
   per-operation overhead. Used in Haskell/Clojure/research; too slow for HFT,
   but an interview topic.

## Lock-Free Stack (Treiber)
1. `new_node = Node(value)`; loop: snapshot `old_top = top`, set
   `new_node.next = old_top`, then `CAS(top, old_top, new_node)`. If the CAS
   fails (another thread swung top), re-read and retry.
2. Loop: snapshot `old_top = top`; if it's None return empty; else
   `CAS(top, old_top, old_top.next)`. On success return `old_top.value`; on
   failure re-read and retry.
3. At least one thread always makes progress via the CAS retry loop — no lock
   is held, so it can't deadlock, and there's no priority inversion (a
   preempted thread never blocks others). The trade is blocking for spinning.
4. Thread A reads top=X and is preempted; Thread B pops X, pops Y, and pushes
   X back on top. A wakes, its `CAS(top, X, X.next)` sees X and SUCCEEDS, but
   X.next now points to freed/wrong nodes — the stack is corrupt. Fixes:
   (1) tagged pointers (version counter bumped every CAS), (2) hazard pointers
   (defer reclamation until no thread references the node), (3) a GC that
   prevents node reuse.
5. In Python/Java the GC won't reclaim a node while any thread still
   references it, so the "same pointer reused for a different node" situation
   that triggers ABA basically can't happen. In C/C++ you manually free nodes,
   so a freed node's address can be reused immediately — hence hazard pointers
   / tags are needed.
6. Back-off spaces out failed CAS retries so contending threads don't
   thundering-herd, cutting wasted retries. Under the GIL threads are
   serialized anyway, so the Treiber stack's simulated CAS (a tiny lock) just
   adds overhead vs a plain locked stack — lock-free only shines on real
   many-core hardware with true atomics.
7. Because of ABA / use-after-free: another thread may still hold a reference
   to that node (e.g. reading its `next`), so freeing it immediately could let
   its address be reused and fool a concurrent CAS, or cause a dangling read.
   You must defer reclamation via hazard pointers or epoch-based reclamation.
8. Push CAS uses `release` on success (publishes the new node and everything
   written before it) and `relaxed` on failure (just retry). Pop uses
   `acquire` so the popped node's contents are visible after the load. This is
   the minimal ordering that keeps the handoff correct.

## Lock-Free Queue (Michael-Scott)
1. So enqueue touches only the tail and dequeue touches only the head —
   producers and consumers rarely contend on the same pointer, unlike a single
   shared pointer.
2. It's a permanent front node holding no data, so the queue is never truly
   "empty" with head=tail=None. That kills the empty-queue special case: head
   always points to a valid node, so dequeue is always "swing head to
   head.next".
3. Step 1: `CAS(tail.next, None, new_node)` links the new node after the
   current tail (tail still points at the old node — it "lags"). Step 2:
   `CAS(tail, old_tail, new_node)` advances the tail pointer forward.
4. Between the two enqueue steps the tail lags behind the real last node. Any
   thread that observes `tail.next != None` HELPS by doing the step-2 CAS to
   advance the tail before proceeding with its own enqueue. This guarantees
   system-wide progress even if the original enqueuer stalls between steps.
5. Read head, tail, and `first = head.next`; if head==tail and first is None
   the queue is empty (return None); if head==tail but first exists, help
   advance the lagging tail; otherwise read `first.value` and
   `CAS(head, head, first)` — on success the old sentinel is dropped and
   `first` becomes the new sentinel; return the value.
6. It's a consistency snapshot check: tail (and its `.next`) can change under
   you between reads, so re-reading `tail is self.tail.get()` confirms the
   snapshot is still coherent before you act on it — avoids acting on a torn
   view of the two pointers.
7. Producers contend on the tail (and its `.next`), consumers on the head; a
   producer and a consumer generally don't touch the same pointer. The tail
   lags in the window between linking the new node (step 1) and advancing the
   tail pointer (step 2).
8. Under the GIL all threads are serialized, so the M&S queue's extra atomic
   bookkeeping and simulated CAS just add overhead over a `deque + Lock`. Its
   advantage (no blocking under contention) only materializes with real
   hardware atomics on many cores.

## Atomic Patterns & GIL Atomicity
1. The GIL lets only one thread run bytecode at a time and releases only
   BETWEEN bytecodes, so any operation that compiles to a SINGLE bytecode is
   effectively atomic — e.g. `L.append(x)` (LIST_APPEND), `d[k] = v`
   (STORE_SUBSCR), and reading a variable.
2. `x += 1` compiles to LOAD, ADD, STORE (multiple bytecodes); the GIL can
   release between them. Two threads both LOAD 5, both ADD to 6, both STORE 6
   — two increments collapse into one: a lost update.
3. GIL-atomicity is a CPython IMPLEMENTATION detail, not a language guarantee:
   Jython/IronPython/PyPy have no GIL, free-threaded CPython (PEP 703) may
   remove it, and compound (check-then-act) operations are never atomic
   anyway. Use real synchronization (Lock, queue, immutable snapshots).
4. `SimpleQueue` is an unbounded, thread-safe FIFO with a fast C
   implementation and no `maxsize` / `task_done` / `join`. It's simpler and
   faster than `queue.Queue` — ideal for basic producer-consumer messaging
   where you don't need bounds or task tracking.
5. Keep shared state as a single immutable reference (tuple/namedtuple/
   frozenset). Readers just read the reference — always a consistent snapshot,
   no lock. Writers build a NEW immutable object and do one atomic reference
   assignment. No reader ever sees a half-built state; the old object stays
   valid until GC collects it. Great for read-heavy config/market-data
   snapshots.
6. If data never changes, there's nothing to race on — readers can't observe a
   partial mutation because there is no mutation. So immutable types (tuple,
   frozenset, str, int) need no synchronization to share.
7. When operations are compound (LOAD/ADD/STORE, or check-then-act), when
   running on a non-CPython runtime with no GIL, or under free-threaded
   CPython. In all these, single-bytecode atomicity either doesn't exist or
   doesn't cover your operation.
8. It allocates a queue node per item, so it trades memory for lock-free
   simplicity — great for message passing but wasteful for raw counting (a
   plain lock-protected or atomic counter is far cheaper than pushing N items
   and summing them).

## Concurrent Data Structures (Striping, COW, Seqlock, RCU)
1. The GIL only makes individual bytecodes atomic, not a read-modify-write
   sequence. `read dict[k] → modify → write dict[k]` spans multiple bytecodes,
   so two threads can interleave and lose an update — a compound op is never
   atomic.
2. Split the key space into N stripes, each with its own lock; a key maps to
   `hash(key) % N`. Threads touching keys in different stripes never contend,
   so it removes the single-global-lock bottleneck while staying correct.
3. Readers get an immutable snapshot reference with zero cost and no lock;
   writers copy the whole structure, mutate the copy, and atomically swap the
   reference (O(n) per write). Ideal for read-heavy workloads with rare
   writes.
4. Reads pay ZERO overhead (no lock, no atomic — just read the shared
   reference). Writers copy the data, mutate the copy, and atomically swap the
   pointer; the OLD copy is freed only after a GRACE PERIOD — once all
   pre-existing readers have finished (in Python, when its refcount hits 0).
   Perfect for read-99%/write-1% data like routing tables and config.
5. A sequence counter is even when stable, odd while a writer is active.
   Readers loop: read seq (s1), read the data, read seq again (s2); if s1 is
   odd or s1≠s2 a writer intervened, so retry. Writers bump seq to odd, write,
   bump to even (exclusive among themselves). Readers take no lock and never
   block writers — they're wait-free on the happy path (may retry).
6. RCU: readers NEVER retry; the writer pays copy + swap + grace period —
   better for larger/complex structures. Seqlock: readers may retry; the
   writer just bumps a counter — better for small hot structs that fit a cache
   line (timestamps, market quotes).
7. Spread updates across N sub-counters (each with its own lock); the total is
   the sum of all shards. Threads increment different shards without
   contending, eliminating the single-lock bottleneck — use it for
   write-heavy counters (metrics, hit counts).
8. By read/write ratio: RCU/COW for read-heavy (cheap reads, expensive
   writes), lock striping for balanced access, sharded counters for
   write-heavy. And always verify correctness (totals match) before tuning for
   speed.

## SPSC/MPMC Ring Buffers & the Disruptor
1. A fixed-size circular array used as a queue (index = pos & (cap−1)). Good
   for low latency because: (1) NO allocation — pre-allocated at startup,
   (2) cache-friendly sequential access, (3) no lock needed for SPSC,
   (4) bounded, giving natural back-pressure when full.
2. Because each pointer has exactly ONE writer: only the producer writes
   `tail`, only the consumer writes `head`. No two threads race to update the
   same variable, so you never need CAS — just acquire-release ordering
   (producer release-stores tail after writing data; consumer acquire-loads
   tail before reading).
3. Power-of-2 lets you compute the index with a bitmask `& (cap−1)` instead of
   a slower modulo. Bounded means no allocation after init, natural
   back-pressure (producer waits/spins when full), and predictable
   cache-friendly memory reuse — you also reserve one slot to distinguish full
   from empty.
4. MPSC: multiple producers → tail needs CAS (atomic claim); single consumer →
   head is a plain read. MPMC: both head and tail need CAS. Hierarchy (C/C++
   ~numbers): SPSC ~15 ns >> MPSC ~30 ns >> MPMC ~60 ns >> lock-based
   queue ~2000 ns.
5. BusySpin (~10 ns, 100% of a core — HFT hot path, needs a dedicated pinned
   core), Yield (~1 µs, moderate CPU — low-latency but shared cores), Sleep
   (~1-10 ms, near-zero CPU — throughput/logging), Block/condition-variable
   (~2-50 µs, zero CPU while waiting — general purpose). Matching engine →
   BusySpin on a dedicated core; logging queue → Block; market-data handler →
   spin-then-yield hybrid.
6. Sequence numbers instead of head/tail pointers (index = seq & mask); a
   power-of-2 ring; single-producer needs no CAS (just a release store),
   multi-producer needs one CAS to claim; cache-line padding between sequence
   counters to avoid false sharing; and batching (consumers drain many entries
   per wake). "Mechanical sympathy" — work with the cache hardware. LMAX does
   6M orders/sec on one thread.
7. Two independent variables (e.g. producer_seq and consumer_seq) that share a
   64-byte cache line: writing one invalidates the other in remote cores'
   caches, ping-ponging the line between cores (~60 ns penalty). Fix: pad each
   to its own cache line (`alignas(64)` / dummy longs / Java @Contended) so
   writes don't collide.
8. The consumer calls `barrier.waitFor` once and gets the HIGHEST available
   sequence, then processes from its position up to that without re-checking —
   amortizing the wait/barrier cost over N items. Under load more items arrive
   while it processes, so the batch grows naturally, and throughput scales with
   load (e.g. 1M msg/s at batch 64 → ~15,625 checks/s).
9. Bounded ring buffers give predictable memory, no allocation in the hot
   path, natural back-pressure (a feature — the producer slows when consumers
   lag), and cache-friendly reuse. Unbounded queues allocate per enqueue,
   chase pointers (cache misses), grow without limit under overload, and can
   OOM. HFT is always bounded.
