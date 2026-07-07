# Recall — Week 7: Lock-Free Programming

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week7_lock_free`.

## Day 58 — Memory Ordering and Memory Barriers
- Q: Name the three sources of memory reordering and why store buffers are dangerous.
  A: Compiler reordering (moves independent loads/stores), CPU out-of-order
     execution (reorder buffer runs later instrs during cache misses), and
     per-core store buffers. Store buffers mean a core's write is visible to
     itself immediately but invisible to other cores until it drains.
- Q: Define acquire vs release ordering with the "leak" mnemonic.
  A: Acquire (on a load): nothing after it can move up before it — "nothing
     leaks up past an acquire." Release (on a store): nothing before it can
     move down after it — "nothing leaks down past a release." Paired, they
     form a happens-before edge from releaser to acquirer.
- Q: On x86-TSO, which single reordering is allowed and which classic algorithm does it break?
  A: Only store→load reordering (a load can move ahead of an earlier store
     to a different address); load-load, load-store, store-store are all
     forbidden. That store-load reordering is exactly what breaks Dekker's
     algorithm — fix with an mfence (STORE-LOAD barrier) between the flag
     write and the opponent's flag read.
- Q: Why does the acquire-release producer-consumer handoff guarantee the consumer sees the data?
  A: The producer does `data=42` then release-stores `flag=true`; the
     release keeps data's write before the flag publish. The consumer
     acquire-loads flag, and the acquire ensures its later read of data sees
     everything the producer did before the release — happens-before.
- Q: What role does CPython's GIL play in memory ordering, and what removes it?
  A: Every GIL acquire/release acts as an implicit full (seq_cst) barrier,
     so reordering between Python-level statements is unobservable.
     Free-threaded Python (3.13+, --disable-gil) and C extensions that
     release the GIL remove this safety net.

## Day 59 — Lock-Free Programming Theory
- Q: Describe the CAS operation and the retry loop that's the backbone of lock-free code.
  A: CAS(addr, expected, new) atomically reads addr, and only if it equals
     expected writes new — returning success/failure. The pattern: read the
     current value, compute the new state, CAS; on failure re-read the fresh
     value and retry ("optimistic retry loop").
- Q: Distinguish blocking, lock-free, and wait-free progress guarantees.
  A: Blocking: if the lock holder stalls, all waiters stall. Lock-free: at
     least ONE thread always makes progress (system never deadlocks).
     Wait-free: EVERY thread finishes in a bounded number of steps.
     Hierarchy: wait-free > lock-free > obstruction-free > blocking.
- Q: Explain the ABA problem and the version-counter fix.
  A: A CAS reads value A, a competitor changes A→B→A, then the CAS succeeds
     seeing A even though the state changed underneath — silently wrong. Fix:
     attach a monotonic version tag so (A,v1) ≠ (A,v2); the CAS on the pair
     detects the change.
- Q: What does linearizability mean and why is it the correctness bar?
  A: Each operation appears to take effect atomically at a single instant
     between its invocation and response, so the concurrent history matches
     some valid sequential order. It's the standard that lets you reason
     about concurrent data structures as if operations were sequential.
- Q: How does exponential backoff help a contended CAS loop, and what's the tradeoff?
  A: On repeated CAS failure, threads sleep for exponentially growing
     (jittered) delays, spreading out retries so they stop hammering the
     same cache line (thundering herd). It trades a little wall-clock latency
     for far fewer wasted CPU cycles.

## Day 60 — Lock-Free Stack (Treiber Stack)
- Q: Walk through Treiber push and pop in terms of CAS on the top pointer.
  A: Push: create node, snapshot old_top, set node.next=old_top, then
     CAS(top, old_top, node); retry on failure. Pop: snapshot old_top (None
     → empty), then CAS(top, old_top, old_top.next) and return old_top.value;
     retry on failure. No locks, no deadlock, no priority inversion.
- Q: Why is the ABA problem the main hazard for a Treiber stack, and its solutions?
  A: Thread A reads top=X, is preempted; B pops X, pops Y, pushes X back; A's
     CAS sees X and succeeds but Y is lost / stack corrupt. Solutions: tagged
     pointers (version counter per CAS), hazard pointers (defer reclamation
     while a thread holds a reference), or a GC language that won't reuse the
     node while referenced.
- Q: What does lock-free progress actually guarantee if one pusher stalls mid-operation?
  A: Because the only shared mutation is a single CAS on top, a stalled
     thread holds no lock — other threads' CAS attempts still succeed, so at
     least one thread always makes progress. No thread can block the system.
- Q: Why does the Python demo simulate CAS with a lock, and is the algorithm still valid?
  A: Python lacks a native atomic pointer/CAS, so the demo wraps the top
     swap in a tiny lock. The algorithm structure (snapshot → link → CAS
     retry) is identical to the real lock-free version — only the CAS
     primitive differs (a single CMPXCHG in C++).

## Day 61 — Lock-Free Queue (Michael-Scott)
- Q: Why does the Michael-Scott queue separate head and tail pointers?
  A: Enqueue touches only tail and dequeue touches only head, so producers
     and consumers rarely contend with each other — far less cache-line
     bouncing than a single-pointer structure.
- Q: What problem does the sentinel (dummy) node solve?
  A: It removes the empty-queue special case where head=tail=None would make
     enqueue and dequeue race on both pointers. With a sentinel, head always
     points to a valid node, so dequeue is always "swing head to head.next" —
     simpler, fewer corner cases.
- Q: Explain the two-step enqueue commit and the "helping" mechanism.
  A: Step 1: CAS(tail.next, None, newNode) to link the node. Step 2:
     CAS(tail, oldTail, newNode) to advance tail. Between steps tail "lags";
     if another thread sees tail.next != None it HELPS by advancing tail
     before enqueuing its own node — guaranteeing system-wide progress even
     if the enqueuer stalls between steps.
- Q: How does dequeue commit, and why re-read head before the CAS?
  A: Dequeue reads head, tail, first=head.next; if the queue isn't empty it
     CAS(head, oldHead, first) and returns first.value. Re-reading head
     (checking `head is self.head.get()`) ensures a consistent snapshot so a
     concurrent dequeue hasn't already moved head underneath.

## Day 62 — Atomic Patterns and SimpleQueue
- Q: Which operations are atomic under the GIL and which are not — with an example of each?
  A: Single-bytecode ops are effectively atomic: L.append(x) (LIST_APPEND),
     d[k]=v (STORE_SUBSCR), a bare reference read. Compound ops are not:
     x += 1 compiles to LOAD, ADD, STORE and the GIL can release between them
     → lost updates.
- Q: Why must you never rely on GIL atomicity for correctness?
  A: GIL atomicity is a CPython implementation detail, not a language
     guarantee — Jython/IronPython/PyPy differ, and free-threaded CPython
     (PEP 703) may remove it. Use a Lock for correctness regardless.
- Q: Explain the snapshot-and-replace pattern and why readers need no lock.
  A: Keep shared state as one immutable reference (tuple/namedtuple/
     frozenset). Readers just read the reference — always internally
     consistent. Writers build a NEW immutable object and do a single atomic
     reference assignment; no reader ever sees a half-built state because the
     object never mutates and the swap is atomic. Ideal for read-heavy state.
- Q: Why is queue.SimpleQueue a good producer-consumer channel, and its limits vs queue.Queue?
  A: It's a fast C-implemented unbounded thread-safe FIFO needing no external
     locking. It drops maxsize and task_done/join, making it simpler and
     faster — but you can't bound it or use join-based coordination.

## Day 63 — Concurrent Data Structures
- Q: How does lock striping reduce contention, and what determines the stripe?
  A: The key space is partitioned into N segments, each with its own lock;
     `hash(key) % N` picks the stripe. Threads operating on keys in different
     stripes never contend, unlike a single global lock.
- Q: Contrast RCU and seqlock: who pays what, and where each fits.
  A: RCU: readers pay ZERO (no lock/atomic, just read the reference), writer
     copies-mutates-swaps and waits a grace period to free the old copy —
     best for complex, read-99% data. Seqlock: readers may retry (bracket a
     read with two checks of an even/odd sequence counter, retry if it
     changed or is odd), writer just bumps the counter — best for small,
     hot, cache-line-sized structs (timestamps, quotes).
- Q: How does a seqlock let readers be wait-free without ever blocking the writer?
  A: A reader records s1=seq (spin if odd), copies the data, reads s2=seq;
     if s1==s2 (and even) the read was clean, else retry. Writers bump seq to
     odd, write, bump to even. Readers never take a lock, so they never block
     the writer and the writer never waits for readers.
- Q: When do you pick sharded counters, and how is the total computed?
  A: For write-heavy counting: spread increments across N sub-counters
     (thread id % N picks the shard) each with its own lock, eliminating the
     single-lock bottleneck. Total = sum of all shard values (read under
     each shard's lock).

## Day 64 — SPSC/MPMC Ring Buffers and the Disruptor
- Q: Why does an SPSC ring buffer need no locks or CAS?
  A: Only the producer writes tail and only the consumer writes head — each
     pointer has exactly one writer, so there's no contention. You just need
     acquire-release ordering: producer writes data then release-stores tail;
     consumer acquire-loads tail then reads data.
- Q: Why power-of-2 capacity, and why is bounded preferred for low latency?
  A: Power-of-2 lets `index = pos & (capacity-1)` replace a modulo (a mask
     is much cheaper). Bounded means no allocation after init, natural
     back-pressure when full, and predictable cache behavior (memory reused)
     — unbounded queues allocate per enqueue, chase pointers, and can OOM.
- Q: Why does MPMC need CAS on both head and tail while MPSC needs it on only one?
  A: With multiple producers, several threads race to advance tail → CAS
     needed there; multiple consumers race to advance head → CAS there too.
     MPSC has one consumer, so head is a simple read and only tail (multiple
     producers) needs CAS. Hierarchy: SPSC(~15ns) >> MPSC(~30) >> MPMC(~60).
- Q: Give the four wait strategies and when a matching engine picks each.
  A: BusySpin (~10ns, 100% core) — matching-engine hot path on a pinned/
     dedicated core. Yield (~1μs) — low-latency but sharing cores. Sleep
     (~1-10ms, near-zero CPU) — throughput/logging. Block on CV (~2-50μs,
     zero CPU) — general purpose. Hybrid spin-then-yield-then-block for
     variable load.
- Q: What is false sharing and how does cache-line padding fix it in the Disruptor?
  A: If producer_seq and consumer_seq share a 64-byte cache line, writing one
     invalidates the other in remote caches → the line ping-pongs between
     cores (~60ns penalty). Pad each sequence counter to its own cache line
     (alignas(64)) so independent writes don't invalidate each other.

