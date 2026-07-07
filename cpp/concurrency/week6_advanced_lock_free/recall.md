# Recall — Week 6: Advanced Lock-Free

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week6_advanced_lock_free`.

## Day 41 — Lock-Free Theory: Progress Guarantees and CAS
- Q: State the four progress guarantees from weakest to strongest, one line each.
  A: blocking (a stalled lock-holder stalls everyone — mutex AND spinlock);
     obstruction-free (a thread finishes if it eventually runs alone); lock-free (the
     SYSTEM always advances — at least one thread completes in bounded steps, though
     individuals can starve); wait-free (EVERY thread finishes in bounded own-steps).

- Q: Is a spinlock lock-free? Justify with the definitions.
  A: No. A spinlock has no mutex but is still BLOCKING: if the thread holding it is
     descheduled mid-section, every other thread busy-waits forever and NO thread
     makes progress. Non-blocking is a guarantee about progress, not about avoiding
     the word "lock" or the mutex type.

- Q: Which guarantee does a CAS-loop counter give, and why not wait-free?
  A: Lock-free. On each round some thread's CAS wins (system advances), but a given
     thread can lose its compare_exchange arbitrarily many times under contention —
     unbounded own-steps — so it's not wait-free. fetch_add IS wait-free: one bounded
     hardware RMW, no retry.

- Q: What is a linearization point?
  A: The single instant at which a concurrent operation appears to take effect
     atomically — the moment that fixes its position in a valid sequential order of
     all operations. For a CAS-based push/pop it's the successful compare_exchange.

## Day 42 — The Treiber Lock-Free Stack
- Q: Describe push() on a Treiber stack and justify each memory ordering.
  A: Build a node, set n->next = head (relaxed load — nothing published yet), then
     CAS head from n->next to n. On SUCCESS use RELEASE so a popper that acquire-loads
     head sees the fully constructed node. On FAILURE, compare_exchange rewrites
     n->next with the fresh head for free, and you retry. Use WEAK (spurious failure
     just loops; cheaper on LL/SC).

- Q: Why is immediate `delete` in pop() a use-after-free under concurrent poppers?
  A: T1 reads old=head (node A) planning to swing to A->next; T2 pops A and deletes
     it; T1 then dereferences old->next — freed memory. Naive delete is unsafe with
     concurrent poppers. Fix with hazard pointers, epoch-based reclamation, RCU, or
     atomic<shared_ptr<Node>>.

- Q: What is the ABA problem and how do you defeat it?
  A: CAS checks a VALUE, not a history. If head goes A -> B -> A (node A recycled)
     between a popper's read and its CAS, the CAS sees "still A" and succeeds wrongly
     — installing a stale next and losing B. Defeat it with a tagged/versioned pointer
     (CAS a {ptr,counter} pair so the tag differs after reuse), DCAS, or a reclamation
     scheme that blocks node reuse while a reader holds it.

## Day 43 — The Michael-Scott Lock-Free Queue (MPMC FIFO)
- Q: Why does the dummy (sentinel) node remove the empty-queue race?
  A: The queue always holds >=1 node; head points at the dummy and the first real
     value is head->next. Without it, an empty queue would need head and tail both
     null at once, which two threads can't update atomically. With a dummy, "empty" is
     simply head==tail && head->next==null, and enqueue/dequeue never touch a null
     head or tail.

- Q: Enqueue is two atomic steps — why is a lagging tail normal, and what do threads do about it?
  A: Enqueue is (a) CAS the new node into tail->next, then (b) swing tail forward to
     it. Between (a) and (b) tail is stale (one behind the real last node). Any thread
     that notices (tail->next != null) HELPS by swinging tail forward before
     proceeding. This cooperative helping is what keeps a multi-step op lock-free.

- Q: Why must a dequeuer read the value BEFORE swinging head, and why can't it free the old node immediately?
  A: Once head moves, another dequeuer could retire the node holding the value, so you
     read it first — the correct order-independent rule. Immediate free is a
     use-after-free (another thread may still read it), so nodes are DEFERRED onto a
     retired list and freed at destruction; production uses hazard pointers/epochs.

## Day 44 — Atomic Patterns: Seqlock and the SPSC Ring Buffer
- Q: How does a seqlock give wait-free readers a consistent multi-word snapshot without blocking the writer?
  A: A version counter: the writer bumps it to ODD before writing the payload and to
     EVEN after. A reader samples the counter (retry if odd), reads the data, then
     re-samples: if it changed, a write straddled the read — retry. Readers never
     write, never block the writer, and never observe a torn (half-updated) value.

- Q: Why does an SPSC ring buffer need NO CAS, but an MPMC queue does?
  A: In SPSC exactly ONE thread owns each index (producer owns tail, consumer owns
     head), so handing a slot across is just a release-store and a paired acquire-load
     — no contention, wait-free. In MPMC multiple writers contend for the SAME index,
     so you need CAS (or per-cell sequence tickets) to serialize them.

- Q: For a counter under contention, does fetch_add or a CAS loop win, and why?
  A: fetch_add wins: it's a single unconditional atomic add (one LOCK XADD). The CAS
     loop re-reads and RETRIES every time it loses the race, doing more work as thread
     count grows. Reach for CAS only when you must compute the new value from the old.

## Day 45 — Concurrent Data Structures: Striped Locks and RCU
- Q: What is lock striping and why does it scale, and where can false sharing sneak back in?
  A: Split a map into S shards, each with its OWN mutex; a key hashes to a shard, so
     threads on different shards never contend — near-linear throughput up to S
     concurrent ops for the cost of S locks. False sharing sneaks back if the S
     mutexes are packed onto a few cache lines: locking different stripes still
     ping-pongs one line, so pad them if hot.

- Q: Explain RCU/copy-on-write — why are readers zero-cost, and what's the reclamation catch?
  A: Publish read-mostly data behind ONE atomic pointer. A reader does a single
     acquire-load of an immutable snapshot — no lock, no CAS. A writer builds a whole
     new version and release-swaps the pointer (copy-on-write). The catch is the GRACE
     PERIOD: you can't free the old version until every reader that grabbed it is done
     (deferred to destruction in the lesson).

## Day 45b — Safe Memory Reclamation: Hazard Pointers
- Q: What is the hazard-pointer protect-then-validate dance, and why the re-read?
  A: 1) read head; 2) publish head into your single-writer hazard slot (seq_cst
     store); 3) re-read head — if it changed, retry; 4) now it's safely protected, so
     dereference. The re-read closes the race: either you publish before a retiring
     thread's scan (it sees your hazard and spares the node), or the node was already
     being removed (your re-read differs and you retry). No gap.

- Q: How does reclamation actually happen with hazard pointers — retire, scan, free?
  A: Don't free on pop; RETIRE the node onto a private list. When that list grows past
     a threshold, SCAN every thread's published hazard pointer and free only the
     retired nodes NOBODY is protecting; keep the rest for the next scan. This bounds
     garbage (unlike deferring all frees to destruction).

- Q: Compare hazard pointers vs epoch-based reclamation vs refcounting.
  A: HP bounds memory but costs a store+fence per access. EBR (Linux RCU, Crossbeam)
     tags retired nodes with an epoch and frees once every thread advances past it —
     cheap reads (no per-access store) but a single stalled thread pins memory
     forever. Atomic refcounting is simplest but slowest: a write to shared state on
     every read.

## Day 45c — The Bounded MPMC Queue (Vyukov's array queue)
- Q: How does a per-cell sequence number turn a plain ring into a correct MPMC queue?
  A: Each cell has its own atomic seq acting as a tiny state machine. Slot i starts
     seq==i. A producer may write cell i when seq==its ticket pos (empty & mine), then
     sets seq=pos+1 ("full/readable"). A consumer reads when seq==pos+1, then sets
     seq=pos+N (empty one lap later). So many producers serialize on ONE slot without
     a lock, and a slow producer in slot 3 doesn't block others racing into 4,5,6.

- Q: How does a producer claim a cell, and how does it publish the payload safely?
  A: It CAS-increments the shared enqueue_ ticket to claim pos; the winner exclusively
     owns cell pos&mask. It writes data, then does a RELEASE-store of seq=pos+1, which
     publishes both the data and "slot full" to a consumer whose acquire-load of that
     same seq pairs with it. Full is detected as seq < pos (a lap behind still
     occupied) -> push returns false.

- Q: Why is this preferred over Michael-Scott on the hot path, and what do you give up?
  A: It's lock-free AND allocation-free AND reclamation-free — slots are reused, never
     freed, so no hazard pointers needed; and the contiguous array is cache-friendly
     vs pointer-chasing a linked list. The trade-off is FIXED capacity — which is
     exactly the explicit backpressure you want on a market-data/order hot path.

- Q: Why the alignas(64) on enqueue_ and dequeue_?
  A: To stop false sharing: without padding, the producer and consumer counters share
     a cache line, so every producer CAS on enqueue_ invalidates the consumers' line
     holding dequeue_ (and vice versa), collapsing throughput. Padding puts them on
     separate lines.
