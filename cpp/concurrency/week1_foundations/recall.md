# Recall — Week 1: Concurrency Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week1_foundations`.

## Day 01 — Concurrency Fundamentals
- Q: Distinguish concurrency from parallelism precisely, and say which one needs extra hardware.
  A: Concurrency is a STRUCTURING property — multiple tasks in progress over the
     same period, possibly time-sliced on one core. Parallelism is an EXECUTION
     property — tasks running at the same instant on different cores. Parallelism
     requires >1 core; concurrency does not. Parallelism implies concurrency, not
     the reverse.

- Q: Why does `++counter` on a shared variable lose updates, and why is the C++ result UB rather than merely wrong?
  A: `++counter` is load-modify-store (three steps). Two threads can both load the
     same old value, both add 1, both store — two increments collapse into one
     ("lost update"). It's a data race, and in C++ a data race is Undefined
     Behavior: the compiler may assume it never happens and reorder/cache writes,
     so you can't reason about the program at all.

- Q: What do threads of one process share, and why is that both the point and the hazard?
  A: All threads of one process share its address space — the same heap and
     globals. That makes communication cheap (just read/write a variable, no
     copying), but any two threads writing the same variable without coordination
     is a data race. The sharing is the feature and the danger.

- Q: Why does std::thread give true multi-core parallelism when CPython threads don't?
  A: std::thread maps to a real OS thread the scheduler can place on any core, so
     multiple run genuinely in parallel. CPython's GIL serializes bytecode so only
     one Python thread runs Python code at a time — concurrency but not CPU
     parallelism. In C++ you get the parallelism AND full responsibility for
     synchronization.

## Day 02 — Threading Basics: Constructing and Managing std::thread
- Q: How does `std::thread t(f, a, b)` pass its arguments, and how do you make it share a real variable instead?
  A: It DECAY-COPIES a and b into thread-owned storage, then calls f on the copies
     — even an `int&` parameter receives a copy (won't compile for a non-const ref
     without opting in). Wrap with `std::ref(x)` to pass a genuine reference for
     shared mutable state — and then you owe it synchronization.

- Q: What happens if a joinable std::thread is destroyed without join() or detach(), and why was that chosen?
  A: `std::thread::~thread()` calls `std::terminate()`, killing the process. It's
     deliberate: silently joining or detaching would hide the bug. So every thread
     must be joined or detached on every code path.

- Q: What does join() guarantee beyond "the thread finished", and how is that used to return a result?
  A: join() establishes a happens-before edge: everything the worker wrote before
     it ended is visible to the joining thread afterward. std::thread can't return
     a value, so the worker writes into a captured slot and the launcher reads it
     after join() — safe without extra locking because of that edge.

- Q: Why is std::thread move-only, and what does std::jthread fix?
  A: Copyable would mean two owners of one OS thread — who joins it? Move-only
     keeps one owner, one join. std::jthread (C++20) auto-joins in its destructor
     (can't forget) and carries a stop_token for cooperative shutdown. detach() is
     the sharp knife: a detached thread that captured a local by reference is a
     use-after-free once that scope exits.

## Day 03 — Mutexes and RAII Locks
- Q: What exactly does a mutex's critical section buy you, and what discipline must you state for it?
  A: At most one thread executes the critical section at a time, so a
     read-modify-write runs to completion before another can start — no lost
     updates. The discipline: name the invariant, name the mutex that guards it,
     and lock on EVERY access. A datum you sometimes forget to lock is not
     protected at all.

- Q: Why prefer RAII guards over manual lock()/unlock()?
  A: Any early return, break, or thrown exception between a manual lock and unlock
     leaks the lock forever (deadlock). An RAII guard locks in its constructor and
     unlocks in its destructor, so the unlock runs on EVERY exit path including
     exceptions — that's the exception-safety guarantee.

- Q: When do you actually need unique_lock over lock_guard, and what is scoped_lock for?
  A: lock_guard is simplest (lock now, unlock at scope end, no flexibility).
     unique_lock is movable and can unlock/relock early, do deferred/timed locking,
     and works with condition variables. scoped_lock locks one OR MORE mutexes at
     once, deadlock-free. Use unique_lock when you need early unlock or a CV.

- Q: Why keep critical sections short, and how does unique_lock help?
  A: Holding a mutex serializes threads, so long critical sections kill throughput.
     Do expensive work (parsing, formatting, computing) OUTSIDE the lock; only the
     shared-state update goes inside. unique_lock lets you read under the lock,
     unlock early, then do the slow work lock-free.

## Day 04 — recursive_mutex and Lock Granularity
- Q: Why does a plain std::mutex self-deadlock, and what does recursive_mutex change?
  A: std::mutex is not re-entrant: a thread that already holds it and tries to lock
     again waits for a lock only it can release — self-deadlock. This bites when a
     locked method calls another locked method on the same object. recursive_mutex
     keeps an ownership count and only truly releases at zero, permitting
     same-thread re-locking.

- Q: Needing recursive_mutex is usually a smell — what's the preferred design?
  A: Split into a public method that locks exactly once and calls a private
     `*_locked` helper that assumes the lock is already held. No recursion, a
     cheaper plain mutex, and the invariant "who holds the lock" stays obvious.

- Q: Contrast coarse-grained with fine-grained (striped) locking.
  A: Coarse = one big lock around the whole structure: simple and correct but every
     operation serializes on it. Fine-grained / lock striping = many small locks,
     each protecting a slice; operations on different slices run in parallel — more
     throughput under contention, at the cost of complexity, memory, and deadlock
     risk if you ever need two stripes at once.

- Q: Where does fine-grained locking stop helping?
  A: Once lock overhead and cache-coherence traffic dominate, or when the workload
     naturally collides on the same stripe anyway. Past roughly one stripe per core
     the gains flatten — striping adds cost without parallelism to exploit.

## Day 05 — Condition Variables
- Q: What does a condition variable add that a mutex can't provide, and what three things always accompany it?
  A: A mutex answers "who may touch this data"; it can't make a thread wait UNTIL
     the data reaches a state without burning CPU. A CV parks the thread in the
     kernel (0% CPU) until notified. It's always paired with (1) a mutex, (2) a
     predicate over shared state, and used via (3) `wait(lock, pred)`.

- Q: Why must you use `wait(lock, pred)` and never a bare `wait(lock)`?
  A: The predicate form is `while (!pred()) wait(lock);`. It defeats SPURIOUS
     wakeups (the OS may wake a waiter for no reason) by re-checking, and LOST
     wakeups (a notify landing between your check and your wait) by holding the
     mutex around the state change + check. A bare wait can proceed on a false
     alarm or sleep forever having missed the signal.

- Q: When notifying, what must be done under the mutex, and when may notify happen?
  A: The state change (the mutation the predicate tests) MUST happen under the
     mutex so a waiter can't miss it. notify_one/notify_all may be called with the
     lock held or just after releasing it — releasing first avoids the woken thread
     immediately re-blocking on your still-held lock.

- Q: notify_one vs notify_all — what is the thundering herd?
  A: notify_all on N waiters wakes all N; they all contend for the one mutex, N-1
     re-check the predicate, find nothing, and sleep again — wasted wakeups (the
     "thundering herd"). Prefer notify_one when any single waiter can handle the
     event; reserve notify_all for state that genuinely concerns every waiter (e.g.
     shutdown).

## Day 06 — Semaphores, Latches, and Barriers
- Q: How does a counting_semaphore differ from a mutex in count and ownership?
  A: COUNT: a mutex allows exactly one holder; a counting_semaphore<Max> allows up
     to N (acquire takes a permit, release returns one). OWNERSHIP: a mutex must be
     released by the thread that locked it; a semaphore permit can be released by a
     DIFFERENT thread than acquired it — which is what makes it a signaling tool,
     not just a lock.

- Q: What is std::latch, and what is its one-shot property?
  A: A one-shot countdown gate: init with a count, threads call count_down(),
     anyone can wait() until it reaches zero. Once zero it stays open forever
     (single use). Perfect for "wait until all N workers finish startup" or a
     coordinator blocking until all results are in.

- Q: What is std::barrier, and how does it differ from a latch?
  A: A REUSABLE phase synchronizer: N participants each call arrive_and_wait(); all
     block until the N-th arrives, then release together AND the barrier RESETS for
     the next phase. Rule: rendezvous once → latch; rendezvous every round →
     barrier. Its optional completion function runs once per phase boundary on one
     thread.

- Q: When would you use a binary_semaphore instead of a mutex for signaling?
  A: A binary_semaphore is counting_semaphore<1>. Because a permit can be released
     by a thread that never acquired it, it cleanly signals "go!" from thread A to
     thread B — something a mutex (same-thread release) cannot do.

## Day 07 — Deadlocks: Diagnosis and Prevention
- Q: Give the classic deadlock recipe and name it.
  A: Two mutexes taken in opposite orders: Thread 1 locks A then B; Thread 2 locks
     B then A. If T1 holds A and T2 holds B, each waits forever for the lock the
     other holds. This is a LOCK-ORDER INVERSION (circular wait).

- Q: State Coffman's four conditions and the consequence for prevention.
  A: (1) Mutual exclusion, (2) hold-and-wait, (3) no preemption, (4) circular wait.
     ALL FOUR must hold simultaneously for deadlock, so removing ANY ONE prevents
     it. Circular wait is usually the cheapest to break.

- Q: How do you break circular wait, and how does std::scoped_lock avoid deadlock?
  A: Impose a global total order on all mutexes (e.g. by address) and always
     acquire in that order — no cycle can form. std::scoped_lock / std::lock
     acquire multiple mutexes with a try-and-back-off algorithm: they never hold
     one while blocking on another, so no inversion is possible regardless of the
     order you list them.

- Q: Distinguish deadlock, livelock, and lock convoy by symptom.
  A: Deadlock = threads blocked forever, 0% CPU, total hang. Livelock = threads
     keep running and changing state in response to each other but complete no work
     (100% CPU, no progress) — e.g. a try_lock-backoff loop where everyone backs
     off in lockstep. Lock convoy = many threads queue on one hot lock; high
     contention, crawling progress.
