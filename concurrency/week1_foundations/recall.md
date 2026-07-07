# Recall — Concurrency Week 1: Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week1_foundations`.

## Day 01 — Concurrency Fundamentals
- Q: Concurrency vs parallelism — what is the precise distinction, and where does Python's GIL land?
  A: Concurrency = multiple tasks making progress in overlapping periods (they
     interleave). Parallelism = tasks executing at the same instant on separate
     cores. Python threads are concurrent but NOT parallel for CPU-bound work
     (GIL); for I/O they are effectively parallel because the GIL is released.
- Q: A `counter += 1` shared across threads loses updates. Why, given the GIL supposedly serializes?
  A: `+= 1` is not atomic — it compiles to LOAD, ADD, STORE bytecodes. The GIL
     can be released between bytecodes, so two threads read the same value,
     both add 1, and one write is lost. The GIL does NOT make code thread-safe.
- Q: Threads vs processes — the one-line memory tradeoff that drives every choice.
  A: Threads share the same address space -> fast communication but races on
     shared state. Processes have isolated memory -> safe but expensive IPC and
     higher context-switch cost.
- Q: Name the four Coffman conditions and what breaking any one buys you.
  A: Mutual exclusion, hold-and-wait, no preemption, circular wait. Deadlock
     needs ALL four; break any single one and deadlock is impossible.

## Day 02 — Threading Basics
- Q: What is the difference between `.start()` and `.run()` on a Thread, and why does it matter?
  A: `.start()` spawns a new OS thread and calls run() in it. Calling `.run()`
     directly just executes the body in the CURRENT thread — no concurrency at
     all. Always use start().
- Q: A worker thread computes a result — how do you get it back to the caller, and why can't you just return it?
  A: `target` return values are discarded. Communicate via a shared container
     (list/dict) or a queue.Queue; join() then guarantees the write is visible.
- Q: What is a daemon thread and what is the trap with it?
  A: A daemon thread is abandoned when the main program exits — it does not keep
     the process alive. Trap: it can be killed mid-operation with no cleanup, so
     never use daemons for work that must finish (flushing, writes).
- Q: Why do exceptions raised inside a thread often "disappear," and how do you handle them?
  A: An uncaught exception in a worker thread only prints a traceback; it does
     not propagate to the parent or stop it. You must catch inside the thread
     and stash the exception in a shared container / queue to re-raise later.

## Day 03 — OS Memory Model for Concurrency
- Q: Which memory region is where data races happen, and which regions are inherently safe?
  A: The HEAP is shared by all threads -> races live there. Text (code) is
     read-only -> safe. Each thread's STACK is private -> local variables are
     safe. Python twist: all objects live on the heap; "locals" are just
     stack-held references to heap objects.
- Q: Why does a process switch cost far more than a thread switch, at the hardware level?
  A: The TLB (virtual->physical translation cache) is per-process. A process
     switch flushes the TLB, so every memory access is slow until it re-warms.
     Thread switches stay in the same address space and don't flush the TLB.
- Q: How does copy-on-write make fork() cheap, and why does Python undermine it?
  A: fork() copies the page TABLE, not the pages; physical memory is shared
     until a write triggers a per-page copy. Python's refcounting writes to
     every object header on access, forcing copies — use gc.freeze() or spawn.
- Q: RSS vs VSZ, and the rough per-thread vs per-process memory cost.
  A: RSS = physical RAM actually in use (the number that matters); VSZ = total
     mapped virtual space. A thread adds ~100 KB (its stack); a process adds
     ~30-50 MB (a full interpreter copy).

## Day 04 — CPU Caches, Cache Lines, and False Sharing
- Q: What is false sharing and why does it slow threads that touch DIFFERENT variables?
  A: The CPU transfers a whole 64-byte cache line, not single bytes. Two
     variables in the same line are coupled: when thread A writes its variable,
     MESI invalidates the line in thread B's core, so B's unrelated variable
     reloads. The line "bounces" between cores. Fix: pad to 64-byte boundaries.
- Q: In MESI, why is read-sharing free but write-sharing expensive?
  A: Many cores can hold a line in Shared (clean) state simultaneously — reads
     cost nothing. Any write forces the line to Modified and invalidates every
     other copy, so concurrent writers generate constant invalidation traffic.
- Q: Roughly what does a cache hierarchy access cost, and why should a concurrency engineer care?
  A: L1 ~1 ns, L2 ~5 ns, L3 ~15 ns, DRAM ~80 ns; a false-sharing bounce is
     ~40-80 ns. Contended shared state that bounces cache lines can be 10-100x
     slower than the arithmetic suggests — the cost is memory traffic, not CPU.
- Q: Why are lock acquisitions and empty-queue checks bad for branch prediction?
  A: They are unpredictable branches (is the lock free? is the queue empty?). A
     misprediction flushes the pipeline (~15 cycles / ~5 ns). Contended
     synchronization pays this repeatedly.

## Day 05 — Locks — Protecting Shared State
- Q: Why must EVERY access to shared state — reads included — take the same lock?
  A: A data race is unsynchronized access where at least one is a write. If a
     reader skips the lock it can observe a torn/partial update mid-mutation.
     One consistent lock per piece of shared state is what serializes access.
- Q: Why is `with lock:` strongly preferred over manual acquire/release?
  A: It guarantees release even if the critical section raises. A manual
     acquire followed by an exception before release leaves the lock held
     forever -> every other thread deadlocks.
- Q: Mutex vs spinlock — the mechanism difference and when each wins.
  A: A mutex blocks the waiter (OS deschedules it) — good for long or contended
     waits. A spinlock busy-loops burning CPU until free — only worth it for
     very short critical sections where descheduling would cost more.
- Q: What is the guiding rule for critical-section SIZE, and why?
  A: Keep it minimal: do I/O and computation OUTSIDE the lock, hold it only for
     the shared-state mutation. Big critical sections serialize threads and
     create contention/convoying.

## Day 06 — RLock and Lock Granularity
- Q: What exactly makes a plain Lock self-deadlock, and how does RLock avoid it?
  A: A plain Lock has no owner concept: if the same thread acquires it twice
     without releasing, it blocks forever waiting on itself. RLock tracks the
     owning thread + a recursion count, so the owner can re-acquire; it frees
     only when the count hits zero.
- Q: When do you actually NEED an RLock rather than a Lock?
  A: When a locked method calls another locked method on the same object, or in
     recursive algorithms — cases where one thread legitimately re-enters. Prefer
     plain Lock otherwise; it's simpler and slightly faster.
- Q: Coarse-grained vs fine-grained locking — the core tradeoff.
  A: One lock for everything is simple but serializes all access (no
     concurrency). A lock per resource allows true concurrent access to
     independent data but adds complexity and multi-lock deadlock risk. Start
     coarse, measure, refine only where contention is proven.
- Q: You have a fine-grained scheme but throughput is still poor — what's the likely culprit besides granularity?
  A: Lock SCOPE. Even with a per-resource lock, holding it across I/O or heavy
     computation serializes threads. Shrink the held region to the mutation.

## Day 07 — Condition Variables
- Q: What does `wait()` do atomically, and why must you hold the lock to call it?
  A: wait() atomically releases the lock and blocks; on wakeup it re-acquires
     the lock before returning. You must hold the lock so the release-and-sleep
     is atomic — otherwise a notify could slip in between your predicate check
     and the sleep (lost wakeup).
- Q: Why is `while not predicate: cv.wait()` mandatory instead of `if`?
  A: Spurious and stolen wakeups happen: a thread can wake without being
     notified, or another thread can grab the resource first. Re-checking the
     predicate in a while-loop is the only way to guarantee the condition holds
     when you proceed.
- Q: notify() vs notify_all() — when does each apply and what's the risk of the wrong one?
  A: notify() wakes one waiter (single consumer / one waiter benefits);
     notify_all() wakes all (broadcast/shutdown). Using notify() when several
     waiters should proceed can strand threads; using notify_all() when only one
     can proceed causes the thundering herd.
- Q: What is a monitor, and name a Python example.
  A: A monitor bundles data + its lock + condition variables into one object so
     callers never touch the lock directly. queue.Queue is the canonical Python
     monitor (Java's `synchronized`, Go's sync.Cond are others).

## Day 08 — Semaphores
- Q: Mechanically, how does Semaphore(N) work and what does it let you build?
  A: It holds a counter; acquire() decrements (blocking at 0), release()
     increments. It caps concurrency at N — connection pools, rate limiting,
     resource pools all cap "at most N in the critical section at once."
- Q: A Lock is Semaphore(1) — so what does a Lock add that a semaphore lacks?
  A: OWNERSHIP. A Lock is meant to be released by the thread that acquired it; a
     semaphore has no owner, so any thread can release (raise the count). That
     freedom is why semaphores signal across threads but are easier to misuse.
- Q: Why prefer BoundedSemaphore over Semaphore in production?
  A: BoundedSemaphore raises if a release would push the counter above its
     initial value — it catches release-without-acquire bugs that would silently
     inflate the permit count and break the concurrency cap.
- Q: How does Semaphore(0) act as a signal between two threads?
  A: It starts with zero permits, so a consumer's acquire() blocks immediately.
     It stays blocked until a producer calls release() — a one-way "go" signal,
     no shared predicate needed.

## Day 09 — Deadlocks — Detection, Prevention, and Avoidance
- Q: What is the single most practical deadlock-PREVENTION technique and which Coffman condition does it kill?
  A: Global lock ordering — sort locks by a stable key (e.g. id()) and always
     acquire in that order. It makes circular wait impossible, since no two
     threads can hold-and-wait in opposite orders.
- Q: How does a timeout-based approach differ from lock ordering — prevention or recovery?
  A: `acquire(timeout=N)` doesn't prevent the cycle; it DETECTS a stuck wait and
     lets the thread back off, release what it holds, and retry. It's a recovery
     / liveness mechanism, useful when a global ordering isn't practical.
- Q: Why wrap multi-lock acquisition in a context manager?
  A: To enforce the ordering invariant in one place, so callers physically
     cannot acquire the two locks in the wrong order — the safety rule can't be
     accidentally violated at each call site.
- Q: A single thread deadlocks itself on a Lock — what happened and what's the fix?
  A: Self-deadlock: it re-acquired a plain Lock it already holds (e.g. nested
     locked calls). Fix with RLock, which lets the owning thread re-enter.

## Day 10 — Concurrency Failure Modes Beyond Deadlock
- Q: Livelock vs deadlock — how do you tell them apart, and what's the fix?
  A: Deadlocked threads are blocked and idle; livelocked threads are ACTIVE but
     make no progress — they keep reacting to each other in lockstep (e.g. both
     back off simultaneously, forever). Fix: randomized backoff to break symmetry.
- Q: Explain priority inversion with the classic example, and the fix.
  A: A low-priority thread holds a lock a high-priority thread needs, but a
     medium-priority thread preempts the low one — so the high-priority thread
     waits on the medium. Mars Pathfinder (1997) is the canonical case. Fix:
     priority inheritance (the lock holder temporarily inherits the waiter's
     priority).
- Q: What is the thundering herd here, and what's the targeted fix?
  A: notify_all() wakes N waiters but only one can proceed; the other N-1 wake,
     fail the predicate, and re-sleep — wasted work and contention. Fix: use
     notify() when a single waiter benefits; for cache stampede use single-flight.
- Q: Why is starvation common in readers-writers, and how do you cure it?
  A: A continuous stream of readers can hold shared access forever, so a waiting
     writer never gets exclusive access. Fix with fair scheduling: once a writer
     is waiting, block NEW readers so the writer eventually runs.
- Q: Why are these failure modes harder to catch than deadlock in production?
  A: The threads appear to be running normally (CPU active, no hang), so
     overall system activity looks healthy. You must monitor per-thread
     throughput/progress, not just aggregate liveness, to see the stall.
