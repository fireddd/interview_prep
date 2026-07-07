# Recall — Phase 5: Synchronization

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase5_synchronization`.

## Day 35 — Atomic Operations: Foundation of Lock-Free Programming
- Q: How does hardware actually make an operation atomic, and what's atomic for
     free vs what needs a LOCK prefix?
  A: Via the x86 LOCK prefix (bus/cache-line lock) plus MESI — a core takes the
     line Exclusive/Modified to do the read-modify-write indivisibly. Naturally
     aligned loads/stores up to 8 bytes are atomic even without LOCK; any RMW
     (increment, CAS) needs LOCK because it's read-then-write.
- Q: Why is CAS called the universal primitive, and why is fetch-and-add better
     for a counter?
  A: Any lock-free algorithm can be built from CAS (compare-and-swap), always
     inside a retry loop — under contention it FAILS and retries. Fetch-and-add
     (x86 LOCK XADD) never fails: no retry loop, so predictable latency. That's
     why ticket locks and refcounts use fetch-and-add, not CAS.
- Q: What is the ABA problem, and how does CAS differ from LL/SC here?
  A: A value goes A→B→A; a stale CAS still sees A and succeeds even though the
     structure changed underneath (e.g. a recycled node) → corruption. CAS is a
     single instruction, never spuriously fails, but is ABA-vulnerable. LL/SC
     (ARM/RISC-V) monitors the ADDRESS not the value, so it's ABA-immune, but it
     can spuriously fail (cache eviction, context switch). Fixes for ABA: tagged/
     versioned pointers (CMPXCHG16B), hazard pointers, epoch-based reclamation.
- Q: What does an atomic RMW cost, and why does contention explode it?
  A: ~5-50 ns uncontended, but up to 500+ ns under heavy contention. The RMW needs
     exclusive ownership of the cache line, so many cores hammering it cause an
     invalidation storm / cache-line bouncing — the same coherence penalty as
     false sharing. (Atomics ~5-50 ns vs a mutex's 500+ ns is why HFT prefers them.)

## Day 36 — Spinlocks: When Spinning Beats Sleeping
- Q: Why is plain TAS a disaster at scale, and how does TTAS fix it?
  A: Test-and-set issues an atomic WRITE every spin iteration, each needing
     exclusive line ownership → N cores cause an invalidation storm that even
     slows the lock holder. TTAS (test-and-test-and-set) spins on a READ first
     (served from local L1 in Shared state, zero bus traffic) and only attempts
     the write when the lock looks free — dramatically less coherence traffic.
- Q: How does a ticket lock give fairness, and what's its scaling weakness?
  A: fetch_and_add on next_ticket hands each waiter a unique number; you spin until
     now_serving == your ticket; unlock just increments now_serving. That's strict
     FIFO, no starvation, one atomic per acquire. Weakness: all waiters spin on the
     SAME now_serving cache line, so every unlock causes O(N) invalidations.
- Q: Why is the MCS lock the gold standard for many-core / NUMA?
  A: It's queue-based: each thread appends its own node (atomic swap on the tail)
     and spins on a flag in its OWN cache line. Unlock sets only the successor's
     flag → O(1) bus traffic per handoff regardless of waiter count. No shared spin
     line, so it scales to hundreds of cores; it's the basis of Linux qspinlock.
- Q: State the spin-vs-sleep decision rule and why HFT lands on spinlocks.
  A: Spin if the critical section is shorter than a context switch (~1-10 µs);
     sleep if longer. Also sleep if threads > cores (spinning wastes CPU others
     need) or the holder may be preempted. HFT critical sections are 50-200 ns, far
     below a context switch, so spinlocks (with backoff) are mandatory.

## Day 37 — Mutexes & Futexes: The Syscall Behind Every Lock
- Q: What is a futex and what problem does its two-path design solve?
  A: Fast Userspace muTEX = a userspace atomic integer + a kernel wait queue keyed
     by that integer's address. A pure spinlock burns CPU; a pure kernel mutex
     always pays a ~1 µs syscall even though 99% of acquisitions are uncontended.
     The futex fast path is one userspace CAS (~5 ns, no kernel entry); only the
     contended slow path calls FUTEX_WAIT to sleep in the kernel.
- Q: Explain the three-state (0/1/2) encoding and why the "2" is essential.
  A: 0 = unlocked, 1 = locked no waiters, 2 = locked with waiters. The "2" tells
     unlock() it MUST call FUTEX_WAKE. If the state was 1, unlock is pure fast-path
     with no syscall — you only pay the kernel wake when someone is actually
     waiting. Without the has-waiters bit, unlock would either always syscall or
     lose wakeups.
- Q: How does FUTEX_WAIT avoid lost wakeups without holding a lock?
  A: FUTEX_WAIT(addr, expected) atomically checks *addr == expected and only then
     sleeps; if the value already changed it returns EAGAIN instead of sleeping.
     That check-and-sleep atomicity closes the race where a wakeup arrives between
     you deciding to sleep and actually sleeping.
- Q: What is FUTEX_REQUEUE and what problem does it solve?
  A: On a condvar broadcast, waking all N waiters when only 1 can get the mutex
     causes a thundering herd (N-1 wake then immediately re-sleep). FUTEX_REQUEUE
     wakes just one and atomically MOVES the other N-1 from the condvar queue to
     the mutex queue inside the kernel — no mass wakeup. (glibc adaptive mutexes
     also spin ~100 iterations before falling back to FUTEX_WAIT.)

## Day 38 — Read-Write Locks & Seqlocks
- Q: How does an rwlock work, and what is writer starvation?
  A: It tracks a reader count + a writer flag (often one atomic int). Multiple
     readers increment the count; a writer waits for the count to reach 0 then sets
     the flag, blocking new readers/writers. Writer starvation: with reader
     preference, new readers keep barging in ahead of a waiting writer, so if
     readers arrive faster than they drain the count never hits 0 and the writer
     waits forever. In HFT that means stale prices → bad trades (a correctness bug).
- Q: How does a seqlock let writers never block, and what do readers do?
  A: A sequence counter: even = no write in progress, odd = writing. Writer does
     seq++ (→odd), writes data, seq++ (→even), serialised against other writers by
     a mutex but NEVER blocked by readers. Reader: read seq (s1); if odd, retry;
     read the data; read seq again (s2); if s1≠s2, retry. A retry (~10 ns) replaces
     a block (~1 µs).
- Q: What three constraints must a seqlock's data and readers satisfy?
  A: Data must be small (ideally one cache line, copied fast); readers must have no
     side effects (they may read torn/garbage data before the retry check catches
     it); and readers must be able to retry idempotently. Classic uses: Linux
     jiffies/xtime/vdso clock, HFT market-data snapshots.
- Q: Given a read/write ratio, pick Mutex vs RWLock vs Seqlock vs RCU.
  A: Mutex: any ratio, especially write-heavy. RWLock: read-heavy with large reads,
     but can starve writers. Seqlock: rare small writes, writer must never block
     (market data). RCU: read-mostly with essentially zero reader overhead and
     deferred free.

## Day 39 — RCU (Read-Copy-Update)
- Q: What makes RCU reads ~0 ns, and why do rwlocks still cost readers?
  A: An rwlock read does an atomic inc/dec of a shared reader_count plus a barrier;
     with 64 cores that line ping-pongs (contended atomic ~200-1000 ns). RCU
     readers take NO atomics, barriers, or locks — rcu_read_lock() just disables
     preemption on x86 (nearly free) and rcu_dereference() is a plain acquire load.
- Q: Walk the RCU writer sequence and why the pointer publish is safe.
  A: Allocate new, copy *new=*old, modify the copy, then rcu_assign_pointer(gp,new)
     — an atomic store with a write barrier (smp_wmb) so the field writes are
     visible BEFORE the new pointer. Readers therefore see either the fully-old or
     fully-new version, never a torn one. Then wait a grace period before freeing
     old.
- Q: Define grace period and quiescent state — why can you safely free after one?
  A: A grace period is the interval after which all pre-existing RCU read-side
     critical sections have finished. It's detected by observing every CPU pass
     through a quiescent state (context switch, idle, or return to userspace). Once
     that happens, no reader can still hold a reference to the old version, so it's
     safe to free.
- Q: synchronize_rcu() vs call_rcu() — the tradeoff.
  A: synchronize_rcu() blocks the writer until the grace period elapses (simple but
     stalls the writer). call_rcu() is non-blocking: it registers a callback that
     fires after the grace period, keeping the writer's hot path O(1). Userspace
     equivalent = epoch-based reclamation or hazard pointers.

## Day 40 — Memory Barriers in Practice
- Q: Name the three sources of memory reordering and the store-buffer anomaly they
     produce.
  A: (1) compiler reordering of independent ops, (2) CPU out-of-order execution,
     (3) per-CPU store buffers that delay when a write becomes visible to other
     cores. The anomaly: in `x=1;r=y || y=1;r=x` both r's can read 0 — impossible
     in any sequential interleaving — because each store sits buffered while the
     other core's load runs.
- Q: Define acquire and release semantics and the happens-before edge they form.
  A: Acquire = "nothing after me moves before me" (like taking a lock); release =
     "nothing before me moves after me" (like releasing one). A release-store
     paired with an acquire-load of the SAME variable creates a happens-before
     edge: any thread that sees the flag is guaranteed to see all the producer's
     writes that preceded the release.
- Q: Under x86 TSO, what do acquire/release/seq_cst actually cost?
  A: TSO allows only store-load reordering, so acquire and release are FREE — they
     compile to plain MOV. Only a SeqCst store needs an MFENCE (~20-30 ns) to drain
     the store buffer. On ARM/RISC-V (weak, all four reorderings allowed) a
     release-acquire pair needs explicit DMB (~5 ns) — x86 code ported without
     barriers breaks intermittently (0.001-5% failure rate).
- Q: What's the #1 lock-free bug and its fix, and why don't locked programs need
     explicit barriers?
  A: Setting data then a flag without ordering → the reader sees flag=true but
     data=0 (the writes were reordered / not yet visible). Fix: release-store the
     flag, acquire-load it. Locks already embed barriers (acquire on lock via
     cmpxchg, release on unlock), so explicit barriers are only needed in lock-free
     code.

## Day 41 — Lock-Free Kernel Structures
- Q: How does the Treiber stack work, and why is it exposed to ABA?
  A: Lock-free stack via CAS on the head pointer. Push: node.next=head then
     CAS(&head, old, node). Pop: new=head.next then CAS(&head, old, new). ABA: T2
     pops A, pops B, pushes A back; T1's pop still has old=A and next=B saved, so
     its CAS on A succeeds but B is already gone → corruption. Fix: tagged/versioned
     pointers.
- Q: Why does the Michael-Scott queue use a sentinel node and two CAS points?
  A: It's the standard lock-free MPMC queue. A dummy/sentinel node keeps head and
     tail from ever aliasing a real element even when empty. Enqueue: CAS(tail.next,
     NULL, node) then best-effort CAS(TAIL,...) — laggards "help advance" the tail.
     Dequeue: CAS(HEAD, head, head.next). The two independent CAS points let
     producers and consumers progress without a lock.
- Q: Why is memory reclamation the hard problem in lock-free code, and how do
     hazard pointers vs epoch-based reclamation solve it?
  A: With locks, unlock marks a safe boundary; lock-free has none, so a thread may
     hold a loaded pointer just as another frees it → use-after-free. Hazard
     pointers: each thread publishes the pointers it's using; a reclaimer scans all
     threads' lists and defers freeing any that match (precise, bounded waste,
     complex). EBR: a global epoch advances only when all threads observe it; a node
     retired in epoch E is freed at E+2 — simpler, but one stalled thread blocks
     ALL reclamation (unbounded).
- Q: Why does per-CPU data eliminate synchronization, and what must you guard
     against?
  A: Each CPU has its own copy, so a writer increments a LOCAL counter with no
     atomics/locks/cache-line bouncing; readers sum across CPUs (rare, eventually
     consistent). You must preempt_disable so a thread doesn't migrate CPUs
     mid-operation and update the wrong copy.

## Day 42 — Priority Inversion
- Q: Describe the classic priority inversion scenario and why it becomes unbounded.
  A: Low task L holds a mutex; High task H wakes and blocks on it; a Medium task M
     (which doesn't need the mutex) preempts L, so L can't run to release → H is
     effectively stuck at L's priority. With multiple medium tasks each preempting
     L in turn, H is delayed by ALL of them, not just L's critical section, so the
     delay grows without bound.
- Q: What went wrong on Mars Pathfinder (1997) and how was it fixed?
  A: On VxWorks, a HIGH bus-management task shared an information-bus mutex with a
     LOW meteorological task; a MEDIUM comms task preempted the meteo task while it
     held the mutex, blocking the bus manager → watchdog fired → repeated resets.
     Fix: JPL uploaded a patch enabling VxWorks' priority-inheritance flag on that
     mutex (the flag existed, it just wasn't turned on).
- Q: Compare Priority Inheritance (PIP) vs Priority Ceiling (PCP).
  A: PIP is REACTIVE: when H blocks on a mutex held by L, boost L to H's priority
     so M can't preempt it; L finishes fast, releases, reverts. It's transitive
     through a chain and bounds inversion to the CS length (Linux rt_mutex). PCP is
     PREVENTIVE: each mutex has a ceiling = highest priority of any task that will
     ever lock it; a holder immediately runs at the ceiling and can only acquire if
     its priority exceeds all currently-held ceilings — this also PREVENTS deadlock
     but needs static analysis of all users.
- Q: Why does priority inversion matter in HFT and what mitigates it?
  A: Inversion shows up as latency spikes — e.g. a market-data thread blocked by a
     logging thread that holds a lock while a risk thread preempts the logger.
     Mitigations: lock-free structures, CPU pinning + isolated cores, SCHED_FIFO
     with careful priorities, avoiding shared locks across priority levels, and
     kernel bypass (DPDK/SPDK).
