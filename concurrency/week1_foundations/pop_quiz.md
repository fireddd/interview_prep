# Pop Quiz — Python Concurrency, Week 1: Foundations

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech locks`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Concurrency Fundamentals — `day_01_concurrency_fundamentals.py`
1. Concurrency vs parallelism — the one-line difference, and can you be concurrent without being parallel?
2. Why can't Python threads run CPU-bound work in true parallel, and when ARE they effectively parallel?
3. Process vs thread — memory, cost, communication, and blast radius of a crash?
4. Why is `counter += 1` a race condition even in CPython under the GIL?
5. What is a race condition, and what is a critical section?
6. Name the 4 Coffman conditions for deadlock, and what's the most common prevention.
7. What does the GIL actually protect, and what does it NOT protect?
8. What happens during a context switch, and why are thread switches cheaper than process switches?

## Threading Basics & the Thread Lifecycle — `day_02_threading_basics.py`
1. What's the difference between `start()` and `join()`, and what happens if you call `start()` twice?
2. Daemon vs non-daemon thread — behavior at program exit, and what should you NEVER use a daemon for?
3. Walk the thread lifecycle states from creation to termination.
4. Threads have no return value. Name the three patterns to get a result out.
5. What happens to an exception raised inside a thread, and how do you catch it?
6. The lambda-in-a-loop closure pitfall — what goes wrong and the fix?
7. If the main thread exits while workers are still running, what happens to daemon vs non-daemon threads?
8. Which calls give you the current thread, its ID, and the list of all alive threads?

## The OS Memory Model — `day_03_os_memory_model.py`
1. Why are processes isolated but threads share memory — what's the mechanism?
2. In the process memory layout, which segments are shared among threads and which is per-thread? Where do races happen?
3. In CPython, is a "local variable" thread-safe? What lives on the stack vs the heap?
4. What is the TLB, and why does it make process context switches ~10x more expensive than thread switches?
5. Explain copy-on-write after `fork()`. Why is `fork()` nearly instant?
6. Why does Python's refcounting undermine copy-on-write, and what are the three mitigations?
7. RSS vs VSZ — which one tells you real memory pressure?
8. Internal vs external fragmentation — the difference, and how does paging affect each?

## CPU Caches & False Sharing — `day_04_cache_and_false_sharing.py`
1. Give the rough latencies: L1, L2, L3, DRAM. And how big is a cache line?
2. What is false sharing, and what's the fix?
3. What is a cache line and why is it the reason false sharing exists?
4. Name the four MESI states and what each means.
5. Why is read-sharing cheap but write-sharing expensive between cores?
6. What is cache line bouncing, roughly how much does one bounce cost, and its three causes?
7. What is branch misprediction, its cost, and where does it show up in concurrent code?
8. What's the design lesson for concurrent counters given all of the above?

## Locks & Mutual Exclusion — `day_05_locks.py`
1. What are the two states of a `threading.Lock`, and how many threads can hold it?
2. Why should you always use `with lock:` instead of manual `acquire()`/`release()`?
3. Mutex vs spinlock — the difference and when each wins.
4. What do `blocking=False` and `timeout=N` do on `acquire()`?
5. Restate why the GIL does NOT make `counter += 1` thread-safe.
6. What is lock contention, and how do you reduce it?
7. What happens if a plain `Lock` is acquired twice by the same thread?
8. Name two common lock mistakes besides double-acquire.

## RLock & Lock Granularity — `day_06_rlock_granularity.py`
1. What does an RLock track that a plain Lock doesn't, and what does that enable?
2. Give the canonical case where you NEED an RLock.
3. Coarse-grained vs fine-grained locking — the trade-off?
4. What's the practical rule for choosing between Lock and RLock?
5. What is lock scope, and why keep the critical section narrow?
6. When threads touch INDEPENDENT resources, what does fine-grained locking buy you?
7. What's the risk you take on when you move to fine-grained locking?
8. Is RLock or Lock faster, and why prefer Lock by default?

## Condition Variables — `day_07_condition_variables.py`
1. What is a condition variable and what problem does it solve over busy-looping?
2. What does `cv.wait()` do atomically, and why must those steps be atomic?
3. `notify()` vs `notify_all()` — when do you use each?
4. Why must you loop `while not predicate: cv.wait()` instead of `if`?
5. What must you hold before calling `wait()`, `notify()`, or `notify_all()`?
6. Sketch the producer-consumer pattern with a Condition.
7. What is the Monitor pattern, and name a stdlib example of it.
8. What is the convoy effect, and how do you fix it?

## Semaphores — `day_08_semaphores.py`
1. What does a Semaphore's internal counter do on `acquire()` and `release()`?
2. Semaphore vs mutex — counter, ownership, and use.
3. What does BoundedSemaphore add, and why prefer it?
4. Name three real use cases for a counting semaphore.
5. How does `Semaphore(0)` work as a signaling mechanism?
6. How would you limit concurrent DB connections to N?
7. Is `Lock` equivalent to `Semaphore(1)`? Any caveat?
8. Why use the `with sem:` context-manager form?

## Deadlocks — `day_09_deadlocks.py`
1. What's the classic two-lock circular-wait scenario that deadlocks?
2. How does lock ordering prevent deadlock, and why is it the most practical fix?
3. How does breaking each of the four Coffman conditions map to a prevention strategy?
4. How does timeout-based acquisition help, and what's its weakness?
5. What is the Banker's algorithm doing, and where is it actually used?
6. What is self-deadlock (nested locking), and what fixes it?
7. Why wrap multi-lock acquisition in a context manager?
8. Name three real-world deadlock debugging tactics.

## Concurrency Failure Modes — `day_10_failure_modes.py`
1. Livelock vs deadlock — the key difference, and the fix for livelock?
2. What is priority inversion? Walk the three-thread scenario.
3. What was the Mars Pathfinder bug and its fix?
4. What is the thundering herd, and how does `notify()` help?
5. What is starvation, and how does the readers-writers case produce it?
6. Starvation vs deadlock — how does the system look from outside in each?
7. What is priority inheritance and how does it fix priority inversion?
8. Why are these failure modes harder to detect than deadlock, and what should you monitor?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Concurrency Fundamentals
1. Concurrency = multiple tasks making progress in overlapping time (interleaving, possibly on one core); parallelism = tasks executing at the exact same instant on different cores. Yes — you can be concurrent without being parallel (Python threads doing CPU work under the GIL).
2. The GIL is a single mutex that lets only one thread execute Python bytecode at a time, so CPU-bound threads can't run truly in parallel. They ARE effectively parallel for I/O-bound work because the GIL is released during I/O (network, disk, sleep). For CPU parallelism use multiprocessing (each process has its own GIL).
3. Process: independent memory space, heavy (~MBs, OS overhead), communicates via IPC, a crash is contained. Thread: shares the process's heap/code/data (own stack + PC), lightweight (~KBs), communicates via shared variables, but a crash can kill the whole process.
4. `counter += 1` is not atomic — it compiles to LOAD, add const, BINARY_ADD, STORE bytecodes, and the GIL can be released between any two of them, so two threads can both read the old value and both write back the same result → a lost update.
5. Race condition = correctness depends on the relative timing/ordering of thread execution. Critical section = a region of code accessing shared resources that must be run by only one thread at a time.
6. Mutual Exclusion, Hold and Wait, No Preemption, Circular Wait — ALL four must hold at once. Most common prevention: impose a global ordering on lock acquisition (breaks circular wait).
7. It protects CPython's internal data structures from corruption (and makes single-threaded code fast, no locking overhead). It does NOT prevent race conditions in your code or make your logic thread-safe — you still need locks.
8. The OS saves the current thread's registers/PC/stack pointer, loads the next thread's saved state, and resumes it. Thread switches are cheaper because threads share the same address space (page table) → no TLB flush; process switches flush the TLB and cache, costing ~10x more.

## Threading Basics & the Thread Lifecycle
1. `start()` begins execution in a new OS thread; `join()` blocks the caller until the thread finishes (optionally with a timeout). Calling `start()` twice raises RuntimeError — you may start a thread exactly once.
2. Non-daemon (default): the program waits for it to finish before exiting. Daemon: a background thread that is killed immediately when all non-daemon threads exit. NEVER use daemons for work that must complete (file writes, DB commits) — they can be terminated mid-operation.
3. CREATED (object exists, not started) → RUNNABLE (started, waiting for the OS to schedule) → RUNNING (executing on a core) → BLOCKED/WAITING (on a lock, I/O, sleep, or condition.wait; goes back to RUNNABLE on the event) → TERMINATED (run() returned or raised).
4. (1) A shared mutable container (e.g. a dict keyed per thread), (2) a `queue.Queue` the worker puts results into, (3) `concurrent.futures` — `executor.submit(...).result()`.
5. It does NOT propagate to the caller — the thread just dies silently. Catch it inside the worker (try/except → push to an error queue), or install `threading.excepthook` (3.8+) to handle uncaught thread exceptions.
6. A `lambda: print(i)` created in a loop captures the variable `i` by reference, so all threads see the final value. Fix: bind it as a default arg — `lambda x=i: print(x)`.
7. Non-daemon threads keep the process alive until they finish; daemon threads are killed immediately. If you must wait, `join()` each thread before the main thread exits.
8. `threading.current_thread()` (the Thread object), `threading.get_ident()` (unique int ID), `threading.enumerate()` (list of all alive threads); `threading.active_count()` gives the count.

## The OS Memory Model
1. Each process has its own page table → its own virtual address space, so the same virtual address maps to different physical memory (isolation). All threads in a process share one page table → the same virtual address refers to the same physical memory (sharing).
2. Text/code (shared, read-only → no races), Data/BSS (shared → possible races), Heap (shared → where most races happen; every Python object is here). Stack is per-thread and private → local variables are thread-safe by default.
3. The reference (name binding) is on the thread's private stack, so it's safe, BUT in CPython every object it points to lives on the shared heap. So a "local" that holds a reference to a shared object doesn't protect that object — mutating it from two threads still races.
4. The TLB (Translation Lookaside Buffer) is a CPU cache of recent virtual→physical page translations; it's per-process. A process switch uses a different page table, so the TLB must be flushed → every subsequent memory access misses until it re-warms. Thread switches keep the same page table → TLB stays valid.
5. `fork()` copies the page TABLE, not the data; parent and child share the same physical pages, all marked read-only. On the first write to a page, the CPU traps, the OS copies just that one 4KB page to new memory for the writer, and remaps it. It's nearly instant because only the page table is copied, and duplication is lazy.
6. Reading a Python object increments its refcount — a write — which dirties the page and triggers a CoW copy, so forked children share far less memory than expected. Mitigations: `gc.freeze()` before forking, use the `spawn` start method, or use `multiprocessing.shared_memory` for explicit sharing.
7. RSS (Resident Set Size) = physical RAM currently used — this is what matters for memory pressure. VSZ (Virtual Size) = total mapped virtual address space (including unmapped/mmap'd regions), usually much larger and less useful.
8. Internal = wasted space INSIDE an allocated block (asked 9 bytes, got a 16-byte pool chunk). External = enough total free memory but scattered in holes too small for a new allocation. Paging eliminates external fragmentation (fixed-size pages) but creates internal (a partly-filled last page).

## CPU Caches & False Sharing
1. L1 ~1 ns, L2 ~5 ns, L3 ~15 ns, DRAM ~80 ns. Cache line = 64 bytes.
2. Two threads on two cores write to DIFFERENT variables that happen to sit on the SAME 64-byte cache line; the line ping-pongs between cores via MESI invalidations even though the variables are independent — a 10-100x slowdown. Fix: pad each variable onto its own cache line.
3. The CPU never loads a single byte — it loads a whole 64-byte cache line. So two variables in the same line are coupled at the hardware level: a write to one invalidates the whole line, dragging the other along.
4. Modified (this core's only copy, dirty — must write back before others read), Exclusive (only copy, clean), Shared (multiple clean copies), Invalid (stale/absent).
5. Multiple cores reading share the line in the S state with no coherence traffic. A write forces the line to M state and invalidates every other core's copy, so write-heavy shared data triggers constant invalidation messages on the interconnect.
6. When two+ cores repeatedly write the same cache line, it bounces (ping-pongs) between them via MESI invalidations. Each bounce costs ~40-80 ns (cross-core round trip). Three causes: false sharing (different vars, same line), true sharing (same variable, e.g. a shared counter), and lock contention (the lock variable itself bounces).
7. The CPU speculatively executes past a branch by guessing its direction; a wrong guess flushes the pipeline (~15-20 cycles, ~5 ns) and discards the speculative work. In concurrency it shows up in lock-acquisition checks, empty-queue checks, and CAS retry loops — all data-dependent/unpredictable. Fix: branchless code (cmov), sorted data.
8. Avoid a single shared counter (its line bounces on every write). Use per-thread/per-core accumulators kept in their own L1 and aggregate at the end (the reduce pattern); favor read-mostly shared data.

## Locks & Mutual Exclusion
1. LOCKED and UNLOCKED. Only ONE thread can hold it at a time; others block on `acquire()` until it's released.
2. `with lock:` guarantees the lock is released even if an exception is raised inside the critical section; manual acquire/release can leak the lock (and deadlock everyone) if code between them throws.
3. A mutex puts the waiter to sleep (OS deschedules it) — saves CPU but costs a context switch. A spinlock busy-waits in a tight loop — wastes CPU but avoids context-switch latency. Spinlocks win for very short critical sections on multicore; mutexes win for longer ones.
4. `blocking=False` = try once and return True/False immediately without waiting. `timeout=N` = block up to N seconds, returning True if acquired or False on timeout. Both avoid waiting forever on a contested lock.
5. `counter += 1` spans multiple bytecodes and the GIL can release between them, so two threads can interleave a read/read/write/write and lose an update. The GIL protects CPython internals, not your application logic — you need a lock.
6. Contention = multiple threads competing for the same lock, forcing them to serialize (and pay wakeup overhead). Reduce it by minimizing the critical section (do I/O and computation outside the lock) and using finer-grained locks.
7. A plain (non-reentrant) Lock deadlocks — the second `acquire()` blocks forever waiting for the thread's own held lock. Use RLock if the same thread must re-acquire.
8. Any two of: forgetting to release (use `with`), holding the lock during I/O/computation (lock too broadly), and inconsistent discipline — locking writes but not reads (use the SAME lock for every access to the shared state).

## RLock & Lock Granularity
1. An RLock tracks its owner thread and a recursion counter, so the SAME thread can acquire it multiple times (counter++) and must release it the same number of times. That enables reentrant/nested locking without self-deadlock.
2. A locked method that calls another locked method on the same object (or a recursive algorithm) — with a plain Lock the second acquire deadlocks; RLock allows it because the owner is the same thread.
3. Coarse-grained (one lock for many resources) is simple but serializes all access → contention. Fine-grained (a lock per resource) allows concurrent access to independent data but adds complexity and multi-lock deadlock risk.
4. Start with Lock (simpler, slightly faster); switch to RLock only when the same thread needs to re-acquire a lock it already holds.
5. Lock scope = how much code runs while the lock is held. Keep it narrow — do I/O and computation outside, hold the lock only for the shared-state mutation — so other threads spend less time blocked and throughput rises.
6. It eliminates unnecessary contention: threads working on different resources take different locks and proceed truly concurrently. The speedup grows with more threads and more independent resources.
7. More complexity and a higher risk of deadlock when a thread must hold multiple locks at once (you now have to reason about lock ordering). Rule: start coarse, measure contention, refine only where proven necessary.
8. Lock is faster (simpler primitive, no owner/counter bookkeeping). Prefer it by default; reach for RLock only when reentrancy is actually needed.

## Condition Variables
1. A Condition wraps a lock and lets threads sleep until a predicate becomes true (via wait/notify) instead of busy-looping and burning CPU. You must hold its lock to call wait/notify.
2. `wait()` atomically (1) releases the lock, (2) sleeps, and (3) re-acquires the lock before returning. It must be atomic so a `notify()` can't slip in between the release and the sleep and be lost (the lost-wakeup problem).
3. `notify()` wakes at most one waiter — use it when only one waiter can make progress (single consumer). `notify_all()` wakes every waiter — use it for broadcasts/shutdown or when all waiters must re-evaluate their predicate.
4. Because wakeups aren't a guarantee the predicate is true: spurious wakeups (OS wakes without notify), stolen wakeups (another thread consumed the data first), or multiple predicates share one CV. `while` re-checks after each wakeup; `if` checks only once and proceeds on a false condition.
5. The Condition's underlying lock (an RLock by default, or a custom lock you pass in). `with cv:` acquires it; wait/notify require it to be held.
6. Producer: `with cv: buffer.append(item); cv.notify()`. Consumer: `with cv: while not buffer: cv.wait(); item = buffer.pop(0)`. The producer appends and signals; the consumer while-waits then pops.
7. A Monitor is an object bundling private shared state + a lock + one or more condition variables, where every method acquires the lock on entry and releases on exit so callers never touch synchronization. Stdlib examples: `queue.Queue`, `threading.Event`, `threading.Barrier` (also Java's `synchronized`).
8. Many threads pile up on one hot lock with a non-trivial critical section, so they run nearly serially — and each unlock→relock cycle adds an OS context switch (~1-10 μs). Fix: shorten the critical section, lock-stripe, use reader-writer locks, go lock-free, or batch.

## Semaphores
1. `acquire()` decrements the counter and blocks if it's already 0; `release()` increments it (never blocks) and unblocks a waiter. Up to N threads can hold a Semaphore(N) at once.
2. A semaphore has a counter (up to N holders), no ownership (any thread can release, even one that never acquired), and is used for resource limiting/signaling. A mutex is binary, has ownership (only the holder releases), and protects a critical section. A mutex is conceptually Semaphore(1) but with stricter ownership.
3. BoundedSemaphore raises ValueError if `release()` would push the counter above its initial value, catching release-without-acquire / double-release bugs. Prefer it as the default.
4. Connection pools (cap concurrent DB connections), rate limiting (cap concurrent API calls), resource pools (fixed resources like GPUs/printers), and worker throttling in batch pipelines.
5. Start it at 0 so `acquire()` blocks immediately; the producer calls `release()` to signal, which unblocks one `acquire()` in the consumer — a lightweight signal between threads.
6. Use a counting semaphore initialized to the max pool size, e.g. `BoundedSemaphore(10)`. Each thread acquires before opening a connection and releases when done; if all are in use, new threads block until one is freed.
7. Yes for the counting behavior (single holder), but with a caveat: Lock enforces ownership (only the holder can release) while Semaphore(1) does not — any thread could release it.
8. `with sem:` acquires on entry and guarantees release on exit, even if the code inside raises — otherwise an exception could leak a permit and permanently shrink the pool.

## Deadlocks
1. Thread A acquires lock_1 then waits for lock_2; Thread B acquires lock_2 then waits for lock_1. Each holds what the other needs → a cycle in the wait-for graph, and both block forever.
2. Assign every lock a rank (e.g. by `id()` or logical name) and always acquire in ascending rank order. If every thread grabs lock_A before lock_B, no thread can hold lock_B while waiting for lock_A, so the cycle can't form. It's practical because it's a simple, local, static rule.
3. Break Mutual Exclusion → lock-free structures / RW locks for reads. Break Hold-and-Wait → request all locks atomically up front. Break No-Preemption → timeout then release-and-retry. Break Circular Wait → global lock ordering (the most practical).
4. `acquire(timeout=N)` returns False instead of blocking forever, so a thread can back off, release its held locks, and retry — breaking No Preemption. Weakness: the timeout is a guess — too short causes false positives, too long makes detection slow.
5. Before granting a lock it checks whether doing so leaves the system in a "safe state" where every thread can still eventually finish; if not, the requester waits. Used in DB transaction managers and OS resource allocators — too heavy for app-level Python.
6. A single thread acquires the same non-reentrant Lock twice (e.g. a locked method calling another locked method), blocking on its own held lock forever. Fix: use RLock, which lets the owning thread re-acquire via its recursion counter.
7. So the lock-ordering (sort by `id()`) and guaranteed release-on-exit logic live in one place; callers just say which locks they need and can't accidentally violate the ordering invariant or leak a lock on exception.
8. Any three of: reproduce with `time.sleep()` to force interleavings and reduce to 2 threads; get thread dumps via `faulthandler` (Ctrl+\); log every acquire/release with thread name + lock id; inspect `sys._current_frames()`; and by design, never call unknown code while holding a lock and document lock ordering.

## Concurrency Failure Modes
1. In deadlock threads are BLOCKED (low CPU, easy to spot); in livelock threads are ACTIVE and keep responding to each other in lockstep (high CPU, no progress, hard to spot). Fix livelock with randomized backoff so the threads desynchronize.
2. A high-priority thread is blocked on a lock held by a low-priority thread, and a medium-priority thread preempts the low one — so Low can't run to release the lock, and High (the most important) is stuck behind Med. The medium thread effectively blocks the high thread, inverting priorities.
3. The 1997 Mars Pathfinder rover kept resetting: a low-priority thread held a mutex an IPC bus needed, medium-priority comms threads preempted it, the high-priority bus thread missed its deadline, and the watchdog reset the system. Fix: enable priority inheritance in the VxWorks mutex (it existed but was off).
4. Many threads wait on one event; when it fires (e.g. `notify_all()`), all wake but only one can proceed — the rest re-check, find nothing, and go back to sleep, wasting CPU. Fix: use `notify()` to wake just one when only one can benefit (and single-flight for cache stampedes).
5. Starvation = a thread is perpetually denied a resource that periodically becomes available; the system makes progress but THIS thread never gets its turn. In readers-writers, a continuous stream of overlapping readers keeps the read-lock held so a waiting writer never gets exclusive access.
6. Deadlock: NO thread progresses — the system is frozen. Starvation: SOME threads progress while one or more never do — the system looks healthy/working from outside, which is what makes it sneaky.
7. When a high-priority thread blocks on a lock held by a low-priority thread, the holder temporarily inherits the waiter's (high) priority so a medium thread can't preempt it. Low then runs, finishes, and releases the lock quickly for High.
8. Because the threads appear to be running normally (busy or partially progressing) rather than obviously stuck, unlike deadlock. Monitor per-thread throughput / forward progress — not just overall system activity — so you catch a thread doing useless work or being starved.
