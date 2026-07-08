# Pop Quiz — Operating Systems, Phase 5: Synchronization

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech atomics`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Atomic Operations & CAS — `day_35_atomic_operations.py`
1. What makes an operation "atomic," and what three hardware mechanisms provide atomicity on x86?
2. Define compare-and-swap (CAS) and write the CAS-loop pattern.
3. Why is fetch-and-add sometimes preferred over CAS for simple increments?
4. What is LL/SC (load-linked/store-conditional), and how does it differ from CAS? Two key differences.
5. What is the ABA problem, and why is it dangerous in lock-free structures? Name the fixes.
6. Which primitive (CAS or LL/SC) is immune to ABA, and why?
7. Atomicity alone isn't enough — what are the memory-order options and what does each guarantee (seq_cst, acq/rel, relaxed)?
8. What is word tearing, and when can a load/store tear on modern x86?
9. Why are atomic RMW operations expensive at the hardware level?

## Spinlocks — `day_36_spinlocks.py`
1. What is a spinlock, and when does spinning beat sleeping? Give the rule of thumb.
2. What's wrong with a plain test-and-set (TAS) spinlock under contention?
3. How does test-and-test-and-set (TTAS) reduce bus traffic, and what problem does it still have?
4. How does a ticket lock work, and what does it guarantee that TAS/TTAS don't?
5. What is the ticket lock's scalability weakness?
6. How does an MCS lock achieve O(1) bus traffic per unlock?
7. Give the bus-traffic-per-unlock comparison: TAS vs ticket vs MCS.
8. What are backoff strategies, and why use exponential backoff?
9. Why is a preempted spinlock holder catastrophic, especially with more threads than cores?

## Mutexes & Futexes — `day_37_futexes.py`
1. What does "futex" stand for, and what two things is a futex made of?
2. What's the problem with pure spinlocks AND pure kernel mutexes that the futex solves?
3. Walk the fast path vs slow path of a futex lock. What's the cost of each?
4. What do the futex word values 0, 1, 2 encode, and why is the "2" state needed?
5. Why must the check-and-sleep in FUTEX_WAIT be atomic?
6. What is an adaptive mutex (glibc NPTL), and why does it spin before sleeping?
7. What is FUTEX_REQUEUE and what problem does it solve?
8. What is FUTEX_LOCK_PI for?
9. Put numbers on it: uncontended vs contended lock cost, and why the gap drives HFT design.

## Read-Write Locks & Seqlocks — `day_38_rwlocks.py`
1. How does a read-write lock work, and when does it beat a plain mutex?
2. What is writer starvation, and how do you prevent it? What's the trade-off?
3. Reader-preference vs writer-preference vs fair — the difference?
4. How does a seqlock work? Walk the writer and reader protocols.
5. What does an odd vs even sequence counter mean, and when does a reader retry?
6. Why do writers never block in a seqlock, and what's the cost paid instead?
7. When is a seqlock the right choice (and its constraints)?
8. Compare mutex vs rwlock vs seqlock vs RCU in one line each.

## RCU (Read-Copy-Update) — `day_39_rcu.py`
1. What overhead do even rwlock READERS still pay, and how does RCU eliminate it?
2. What is the core RCU insight, and how does it split readers/writers/reclamation?
3. Walk the RCU write-side sequence (copy, modify, publish, reclaim).
4. What is a grace period, and what is a "quiescent state"?
5. Why is an RCU reader safe to see either the old or new version but never a torn one?
6. Walk RCU linked-list deletion — why can't you free the node immediately?
7. When do you use RCU vs rwlock vs mutex?
8. How is RCU done in HFT userspace (no kernel grace periods)?

## Memory Barriers — `day_40_memory_barriers.py`
1. Name the three sources of memory reordering.
2. Explain the store-buffer anomaly where both CPUs read 0 in the classic x=1/y=1 example.
3. Compiler barrier vs hardware barrier — what does each stop?
4. Name the x86 hardware barriers (mfence/lfence/sfence) and what the LOCK prefix implies.
5. Define acquire and release, and how they form a happens-before edge.
6. Which reorderings does x86 TSO allow vs ARM, and why are acquire/release "free" on x86?
7. How do mutex lock/unlock provide implicit barriers, and why don't you need explicit ones with locks?
8. Name the sources of happens-before edges.

## Lock-Free Data Structures — `day_41_lockfree_structures.py`
1. What does "lock-free" mean, and what atomic primitive replaces locks?
2. Why is per-CPU data the simplest "lock-free" technique, and what's its read/write trade-off?
3. How does a Treiber stack work (push/pop via CAS)?
4. How does the Michael-Scott queue work, and why does it use a sentinel node?
5. What is the hard problem that removing locks creates?
6. How do hazard pointers work, and what are their cost/overhead properties?
7. How does epoch-based reclamation (EBR) work, and how does it compare to hazard pointers?
8. How does the ABA problem show up in a Treiber stack, and what fixes it?

## Priority Inversion — `day_42_priority_inversion.py`
1. What is priority inversion? Walk the classic H/M/L + one mutex scenario.
2. What makes it "unbounded," and why is that the real danger?
3. What happened in the Mars Pathfinder incident, and what fixed it?
4. How does the Priority Inheritance Protocol (PIP) work? Is it reactive or preventive?
5. How does the Priority Ceiling Protocol (PCP) work? Is it reactive or preventive?
6. PIP vs PCP — the key differences (when boost, deadlock, config).
7. What is transitive priority inheritance?
8. How do HFT systems avoid priority inversion in practice?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Atomic Operations & CAS
1. An atomic operation completes in a single indivisible step from every other thread's view — no one can observe it half-done. On x86: (a) bus locking via the LOCK prefix (asserts LOCK# so no other core touches the line), (b) cache coherence — acquire the line in Modified/Exclusive (MESI) before the read-modify-write, (c) single-instruction atomicity — a naturally aligned load/store up to 8 bytes is atomic even without LOCK, but RMW always needs LOCK.
2. CAS atomically checks if `*addr == expected` and, if so, sets it to `desired`, returning success (else updates expected for retry). Loop: `old = load(addr); new = f(old); while !CAS(addr, old, new) { old = load(addr); new = f(old); }`. x86: LOCK CMPXCHG.
3. Fetch-and-add (LOCK XADD) NEVER fails — it has no retry loop. CAS can fail under contention (the value changed), forcing retries; for a simple increment, fetch-and-add is faster and wait-free.
4. LL/SC: load-linked sets an exclusive monitor on the address; store-conditional succeeds only if nothing wrote the address in between. Differences from CAS: (1) LL/SC can SPURIOUSLY fail (context switch, cache eviction) requiring retry; (2) LL/SC is immune to ABA (it watches the address, not the value); also it restricts what you can do between LL and SC (short, no memory accesses/branches on some ISAs).
5. ABA: a value goes A→B→A, so a stale CAS still sees A and succeeds even though the structure changed underneath (e.g., a popped-and-freed node was recycled). In a lock-free stack this corrupts the list. Fixes: tagged/versioned pointers (CMPXCHG16B/DCAS), hazard pointers, epoch-based reclamation, or LL/SC.
6. LL/SC — it monitors the ADDRESS, not the value. Any intervening write to that address trips the monitor and fails the store-conditional, so A→B→A is detected even though the final value equals the original.
7. Sequential consistency (seq_cst): all threads see one total order — strongest, slowest (default; x86 LOCK gives it). Acquire/release: enough for most lock-free patterns — acquire blocks later ops moving up, release blocks earlier ops moving down. Relaxed: atomicity only, no ordering — fine for standalone counters.
8. Word tearing is a non-atomic multi-byte write where another thread observes a partially updated value. On modern x86, naturally aligned loads/stores up to 8 bytes don't tear; but unaligned access crossing a cache line can tear, 128-bit values need CMPXCHG16B, and fields packed across word boundaries can tear.
9. An atomic RMW must acquire exclusive ownership of the cache line (invalidating other cores' copies via MESI) and act as a memory barrier, serializing the pipeline. Under contention the line bounces between cores, so each atomic can cost tens to hundreds of ns instead of ~1 ns.

## Spinlocks
1. A spinlock busy-waits (spins) instead of sleeping. Spinning beats sleeping when the critical section is shorter than a context switch (~1-10 µs) — you avoid the ~1-5 µs switch overhead. Rule of thumb: CS < 1 µs → definitely spin; 1-10 µs → spin if few contenders; > 10 µs → sleep.
2. Every TAS iteration issues a WRITE (to set lock=1), which needs exclusive cache-line ownership. Under contention N cores all write the same line, causing an invalidation storm — and the lock HOLDER gets slowed because its line keeps getting invalidated.
3. TTAS spins on a READ (`while *lock == 1`) which hits the local L1 cache — zero bus traffic while the lock is held. It only issues the write (TAS) when the lock looks free. It still has a thundering herd: when the lock is released, all waiters see it and race to TAS at once.
4. Ticket lock uses two counters: a thread does `my_ticket = fetch_and_add(&next_ticket, 1)`, then spins until `now_serving == my_ticket`; unlock just increments now_serving. It guarantees FIFO fairness — threads enter in arrival order, so no starvation and bounded wait.
5. All waiters spin on the SAME cache line (now_serving); when it changes on unlock, it invalidates every waiter's copy → O(N) bus traffic per unlock (an invalidation storm).
6. Each thread spins on its OWN queue node's `locked` flag (own cache line). The lock is a linked list of waiters; on unlock the holder sets only its successor's flag to false, invalidating just that one line → O(1) bus traffic per unlock.
7. TAS: O(N) bus traffic per unlock. Ticket: O(N) per unlock. MCS: O(1) per unlock — the scalable choice.
8. On a failed CAS/TAS, wait before retrying to reduce contention: fixed, exponential (`min(base·2^attempts, max)`), proportional (function of waiters), or randomized backoff. Exponential adapts — light contention retries fast, heavy contention spreads out — smoothing bus load without a fixed penalty.
9. If the holder is preempted while holding a spinlock, every waiter burns CPU for nothing until it's rescheduled. With more threads than cores this is guaranteed to happen and wastes whole timeslices — one reason to prefer sleeping locks or adaptive mutexes when oversubscribed.

## Mutexes & Futexes
1. Futex = Fast Userspace muTEX. It's (1) a 32-bit atomic integer in userspace (the "futex word") plus (2) a kernel-managed wait queue keyed by that word's address. The kernel never modifies the word; userspace uses atomics on it.
2. Pure spinlock burns CPU while waiting (and can starve the holder on one core). Pure kernel mutex always enters the kernel — ~1 µs syscall overhead — even though ~99% of acquisitions are uncontended. The futex gives the best of both: uncontended = userspace CAS (no kernel), contended = sleep in kernel.
3. Fast path: `CAS(futex, 0→1)` succeeds — no syscall, ~5 ns. Slow path: CAS fails, set futex=2 (mark "has waiters"), then `FUTEX_WAIT(addr, 2)` sleeps in the kernel — ~1-10 µs (context switch). Unlock: XCHG to 0; if old value was 2, call FUTEX_WAKE to wake one waiter; if it was 1 (no waiters), no syscall.
4. 0 = unlocked; 1 = locked, no waiters; 2 = locked, has waiters. The "2" state tells the UNLOCKER whether it must make a FUTEX_WAKE syscall — if the word was 1, unlock is a fast-path store with no kernel entry.
5. To avoid a lost wakeup: without atomicity, a thread could check the word (still locked), and then the holder could release + FUTEX_WAKE in the gap before the waiter actually sleeps — the wakeup is missed and the waiter sleeps forever. FUTEX_WAIT atomically re-checks `*addr == expected` and only sleeps if still true.
6. Adaptive mutex: on contention, glibc doesn't immediately FUTEX_WAIT — it checks if the lock owner is running on another CPU and, if so, spins briefly (~100 iterations) since the owner will likely release soon. Only if the owner isn't running or the spin budget is exhausted does it sleep. This avoids the syscall for very short critical sections (common in HFT).
7. On `pthread_cond_broadcast`, waking all N waiters means all try the mutex and N-1 immediately fail and sleep again (N-1 wasted wakeups + sleeps). FUTEX_REQUEUE wakes just 1 thread and atomically moves the other N-1 from the condvar queue to the mutex queue in-kernel — no thundering herd.
8. Priority-inheritance futex. If a high-priority thread blocks on a lock held by a low-priority thread, the kernel temporarily boosts the owner to high priority so it can finish and release — used in real-time and latency-critical HFT paths to avoid priority inversion.
9. Uncontended ~5 ns (one CAS, stays in userspace); contended ~1-10 µs (FUTEX_WAIT syscall + context switch + later FUTEX_WAKE). The ~200-2000x gap is why HFT partitions data per thread to keep locks uncontended (or goes lock-free).

## Read-Write Locks & Seqlocks
1. An rwlock keeps a reader count and a writer flag: many readers hold it in shared mode simultaneously; a writer waits for the count to hit 0 then holds it exclusively, blocking new readers/writers. It beats a mutex on read-heavy workloads (e.g., 95% reads, ~5x throughput) because readers don't block each other; a mutex serializes everything.
2. With reader-preference, new readers keep arriving before existing ones leave, so the writer never sees a zero count and starves. Prevent with writer-preference (once a writer waits, block new readers) or fair FIFO ordering. Trade-off: writer-preference can reduce read throughput under heavy read load.
3. Reader-preference: readers proceed even while a writer waits (max read throughput, can starve writers). Writer-preference: a waiting writer blocks new readers (prevents writer starvation, lowers read throughput). Fair/FIFO: served in arrival order, batching consecutive readers, no starvation for either side.
4. Writer: `seq++` (even→odd), write the data, write barrier, `seq++` (odd→even) — never blocks. Reader: read `s1 = seq`; if odd, retry; read the data; read barrier; read `s2 = seq`; if `s1 != s2`, retry (a write occurred). Loop until s1 == s2 and even.
5. Even = no write in progress; odd = a write is in progress. A reader retries if it saw an odd counter (write ongoing) or if the counter changed between its before/after reads (a write happened during the read, so the data may be torn).
6. The writer just bumps the counter and writes — it never waits for readers. The cost is paid by readers, who may have to retry when they collide with a write. At nanosecond scale a retry (~10 ns) is far cheaper than blocking (~1 µs).
7. Use a seqlock when the protected data is small (ideally fits a cache line), writes are rare, reads must be fast, and you can tolerate reader retries. Classic uses: Linux kernel jiffies/time, HFT market-data price updates. Don't use it if reads have side effects or the data is large (retries get expensive).
8. Mutex: readers and writers all block each other — write-heavy or simple. RWLock: readers parallel, writer exclusive (may starve) — read-heavy with large reads. Seqlock: readers lock-free/retry, writer never blocks — small data, rare writes. RCU: readers zero-overhead, writers do deferred (grace-period) frees — read-mostly data.

## RCU (Read-Copy-Update)
1. Even rwlock readers do an atomic increment/decrement of a shared reader count plus a barrier — that shared line ping-pongs across cores (contended: ~200-1000 ns on 64 cores). RCU readers do NO atomics and NO writes to shared state, so the read side is essentially free (~0 ns on x86 — just disabling preemption).
2. Insight: if readers never modify shared state, they need no locks. RCU splits it: readers access data with zero synchronization; writers copy the data, modify the copy, and atomically publish a new pointer; reclamation waits until all pre-existing readers finish before freeing the old version.
3. `new = copy(old)`; modify `new`; `rcu_assign_pointer(gp, new)` (atomic publish + write barrier so readers see either old or new, never torn); `synchronize_rcu()` waits for a grace period; then `free(old)` (or `call_rcu()` for a non-blocking deferred free).
4. A grace period is the interval after which every pre-existing RCU read-side critical section is guaranteed to have finished. It's detected when every CPU has passed through a quiescent state — a context switch, idle period, or return to userspace. After it, old data is safe to free.
5. Publication is a single atomic pointer swap with a write barrier, so a reader dereferencing the pointer gets either the fully-old object or the fully-new one — never a half-updated struct. Old readers keep using the old object, which stays valid until the grace period ends.
6. Deletion: `rcu_assign_pointer(A->next, C)` splices B out so new readers see A→C; but a reader already ON B can still follow B→C, so B must stay valid. Call `synchronize_rcu()` to wait for those readers to finish, THEN `free(B)`. Freeing immediately would crash any reader still dereferencing B.
7. RCU: read-mostly (>90% reads), reads must be extremely fast, can tolerate briefly-stale reads, data is pointer-based. RWLock: moderate read/write ratio, readers need immediate consistency, data too large to copy. Mutex: write-heavy, in-place modification.
8. Use an atomic pointer (`std::atomic<T*>`) to publish new snapshots, and epoch-based reclamation (or hazard pointers) instead of kernel grace periods to know when old versions are safe to free — so strategy threads never block or bounce a cache line on reads.

## Memory Barriers
1. (1) Compiler reordering — it may reorder independent loads/stores during optimization. (2) CPU out-of-order execution — loads/stores complete in a different order than issued. (3) Store buffers — a store sits in a per-CPU buffer and isn't visible to other cores until it drains.
2. CPU0 does `STORE x=1; LOAD y`; CPU1 does `STORE y=1; LOAD x`. Both stores sit in their store buffers (not yet drained), so each load reads the old value from cache → both see 0. That outcome is impossible in any sequential interleaving — it's purely the store buffer delaying visibility (store-load reordering).
3. A compiler barrier (`asm volatile("" ::: "memory")`, `atomic_signal_fence`) stops the COMPILER from reordering memory accesses across it — zero runtime cost, no CPU instruction. A hardware barrier (MFENCE, DMB) stops the CPU/hardware from reordering — a real instruction with runtime cost.
4. mfence — full fence (all prior loads+stores complete before any after). lfence — load fence (prior loads before later loads; mostly speculation control). sfence — store fence (prior stores visible before later stores; matters for non-temporal stores). The LOCK prefix (lock add, lock cmpxchg) implies a full fence.
5. Acquire: no load/store after it may move before it (nothing floats up). Release: no load/store before it may move after it (nothing floats down). A release-store paired with an acquire-load of the same variable creates a happens-before edge: everything before the release is visible to everything after the acquire once it reads the released value.
6. x86 TSO allows only Store-Load reordering (Load-Load, Load-Store, Store-Store forbidden); ARM allows all four. So on x86, acquire and release loads/stores compile to plain loads/stores (already ordered) — "free"; only the store-load / SeqCst case needs an mfence. On ARM you must emit explicit barriers.
7. `mutex_lock` does an atomic CAS with acquire semantics (an implicit barrier — nothing after the lock floats above it); `mutex_unlock` does a release store (nothing before it floats below). So the critical section is bracketed by barriers automatically — you only need explicit barriers in LOCK-FREE code.
8. (1) Program order within one thread; (2) release-acquire pairs across threads; (3) mutex lock/unlock pairs; (4) thread create/join; (5) volatile writes/reads in Java (not C).

## Lock-Free Data Structures
1. Lock-free means no thread can block another indefinitely — progress is guaranteed system-wide even if a thread is suspended. Locks are replaced by atomic operations, primarily CAS (compare-and-swap).
2. If each CPU has its own copy of a variable, writers need no synchronization at all — they increment their LOCAL counter (no atomics, no cache-line bouncing). Trade-off: fast writes but slow reads, since a reader must sum across all per-CPU copies (an eventually-consistent, rare operation). Used for kernel packet/vm_stat counters.
3. Treiber stack: CAS on the head pointer. Push: read old_head, set node.next = old_head, CAS(&head, old_head, node), retry on failure. Pop: read old_head; if NULL return empty; new_head = old_head.next; CAS(&head, old_head, new_head), retry on failure; return old_head.
4. Michael-Scott queue: two CAS points — one on HEAD (dequeue), one on TAIL (enqueue) — with a sentinel/dummy node so head and tail never alias the same real node (simplifies the empty/single-element cases and lets enqueue and dequeue proceed independently). Enqueue links a node after tail then advances TAIL (best-effort, with helping); dequeue advances HEAD past the sentinel.
5. Memory reclamation: with locks, once you unlock no one is in the critical section, so it's safe to free. Without locks, you can't easily tell whether another thread is still reading a node you want to free — freeing it early causes a use-after-free crash.
6. Each thread publishes the pointers it's currently using in a small per-thread "hazard pointer" array. Before freeing a retired node, the reclaimer scans ALL threads' hazard pointers; if the node appears, it defers the free to a retry list. Properties: O(N·K) scan per reclamation (N threads, K HPs each), bounded unfreed memory (~N·K + threshold), and wait-free for readers (just a store + fence).
7. EBR uses a global epoch counter; each thread announces the current epoch when entering a critical section and deactivates on exit. A retired node from epoch E can be freed once ALL active threads have advanced past E (so none can still hold an E-1 reference). Simpler and lower per-access overhead than hazard pointers, but less precise — a single slow/stalled thread stuck in an old epoch blocks reclamation of everything.
8. Thread 1 reads head = A (saving next = B); Thread 2 pops A, pops B, pushes A back (A reused); Thread 1's `CAS(head, A, B)` succeeds because head is still A — but B was freed, corrupting the list. Fix: tagged pointers (pack a version counter with the pointer so A-with-tag-1 ≠ A-with-tag-3).

## Priority Inversion
1. A high-priority task is blocked waiting on a resource held by a low-priority task. Classic: L acquires a mutex; H wakes and blocks on it; a medium task M (unrelated to the mutex) preempts L; L can't run to release, so H waits behind M. H effectively runs at L's priority for the whole window.
2. It's unbounded when many medium-priority tasks exist: each can preempt L in turn, so H's delay grows with the number of M tasks, not with L's critical-section length. The wait can stretch indefinitely — that's the real danger (missed deadlines / watchdog resets).
3. Mars Pathfinder (1997, VxWorks): a high-priority bus-management task shared an "information bus" mutex with a low-priority meteorological task; a long-running medium-priority comms task preempted the low task while it held the mutex, blocking the high task until a watchdog fired and reset the system — repeated "random" resets on Mars. Fix: JPL uploaded a patch enabling priority inheritance on that mutex; the resets stopped.
4. PIP is reactive: when H blocks on a mutex held by L, the system boosts L's priority to H's level so L runs (M can't preempt it), L finishes and releases, then L reverts to its original priority and H proceeds. Boosting is transitive along the blocking chain. Linux: rt_mutex.
5. PCP is preventive: each mutex gets a "ceiling" = the highest priority of any task that will ever lock it; when a task acquires the mutex it immediately runs at that ceiling. So L, holding a mutex H uses, runs at H's priority from the start — M can't preempt it and H is never blocked. Requires static knowledge of all users; used in Ada protected objects, PTHREAD_PRIO_PROTECT.
6. When boost happens: PIP at contention (reactive), PCP at lock acquisition (preventive). Deadlock: PIP still possible, PCP prevented. Config: PIP needs none, PCP requires setting ceilings. Blocking bound: PIP per-resource, PCP at most one blocking period. Overhead: PIP low (rare path), PCP higher (every lock).
7. If H blocks on Lock1 held by M, and M blocks on Lock2 held by L, then the boost propagates through the whole chain — L is boosted to H's priority (not just M's), so the entire dependency chain runs at the highest waiter's priority.
8. Lock-free data structures (avoid the problem entirely), CPU pinning + isolated CPUs (no other tasks to cause inversion), SCHED_FIFO with correct priorities, avoiding shared locks between threads of different priority, lock-free queues for inter-thread comms, and kernel bypass (DPDK/SPDK) to sidestep kernel scheduling.
