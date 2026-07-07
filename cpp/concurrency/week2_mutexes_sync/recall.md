# Recall — Week 2: Mutexes and Synchronization Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week2_mutexes_sync`.

## Day 08 — The Producer-Consumer Problem (Bounded Buffer)
- Q: What problem does a bounded buffer solve, and what is backpressure?
  A: Producer and consumer run at different, unpredictable speeds. A fixed-capacity
     queue between them bounds memory: when full the producer waits, when empty the
     consumer waits. Backpressure = a slow consumer forcing a fast producer to
     pause, coupling the two sides' throughput and capping memory.

- Q: Why does a bounded buffer use TWO condition variables, and what predicate does each guard?
  A: not_full_ guards "size < capacity" (producers wait on it, a pop signals it);
     not_empty_ guards "size > 0" (consumers wait on it, a push signals it). Two
     CVs mean a push only wakes consumers and a pop only wakes producers — no
     wasted cross-wakeups.

- Q: Why must you wait in a while-loop on the predicate rather than a bare `if`?
  A: Two reasons. Spurious wakeups: the OS may wake a waiter with no signal, so you
     re-check before trusting the world. Stolen wakeups: with several waiters
     another thread may grab the slot between your wakeup and reacquiring the lock,
     so the promised condition is already false. `wait(lock, pred)` is exactly that
     while-loop written for you.

- Q: Why is a CV called a "wakeup bell, not state", and where does the real state live?
  A: A CV carries no data — it only wakes threads to re-test a predicate. The real
     state (the queue and its size) lives in ordinary variables the mutex protects.
     You pair a CV with a mutex and a boolean predicate; the CV itself remembers
     nothing.

## Day 09 — Producer-Consumer at Scale (MPMC + Graceful Shutdown)
- Q: In MPMC, how does a close()-flag shutdown drain cleanly, and why beat poison pills?
  A: close() sets a `closed_` flag under the lock and notify_all()s BOTH CVs.
     Predicates become "queue non-empty OR closed"; pop() returns nullopt only when
     closed AND drained, so in-flight items are consumed first. close() is O(1),
     needs no head count, and can't be lost or double-counted — poison pills need
     one sentinel per consumer and can be mis-counted with work-stealing.

- Q: With ONE shared CV for producers and consumers, why can notify_one lose a wakeup?
  A: A push's notify_one may wake another PRODUCER (who still can't proceed) while
     the consumer that could take the item stays asleep — a usable signal delivered
     to a thread that can't use it, and the needer sleeps on. Fix: two CVs so each
     signal targets a thread that can make progress; or if forced to share one CV,
     you MUST notify_all.

- Q: Why not just notify_all everywhere to be safe?
  A: It's always correct but O(N) wakeups per item: 200 threads wake, 199 re-check,
     fail, and sleep again — the thundering herd. Two CVs + notify_one wakes exactly
     one useful thread per item. Reserve notify_all for one-shot broadcasts like
     close() that every waiter must observe.

- Q: Why should push() after close() return false rather than silently drop the item?
  A: So a producer LEARNS the pipeline is gone (push returns false) rather than
     blocking forever or losing the item quietly. Rejecting cleanly lets the
     producer stop; silent loss hides a bug.

## Day 10 — The Readers-Writers Lock (std::shared_mutex)
- Q: What does shared_mutex allow that a plain mutex doesn't, and what is the core invariant?
  A: Any number of readers may hold it at the SAME time (shared_lock), but a writer
     gets it exclusively (unique_lock — no readers, no other writer). Invariant:
     while any unique_lock is held, zero shared_locks are held, and vice versa —
     which is what makes concurrent reads safe from ever seeing a half-finished
     write.

- Q: When is a shared_lock actually MORE expensive than a plain mutex?
  A: shared_mutex tracks a reader count with atomics, so every reader does an atomic
     read-modify-write to enter and leave. For a tiny critical section (read one
     int) that bookkeeping can cost more than a plain mutex with no work to overlap.
     The win needs reads that are frequent, genuinely concurrent, AND long enough
     that overlapping beats the bookkeeping.

- Q: What is reader- vs writer-preference, which starves which, and what does the C++ standard guarantee?
  A: Reader-preference lets new readers slip in while a writer waits → writer
     starvation. Writer-preference blocks new readers once a writer is queued →
     reader starvation. The standard does NOT specify shared_mutex's policy, so
     never rely on fairness for correctness.

- Q: Why don't per-field atomics give a consistent snapshot, and how does a seqlock give lock-free reads?
  A: Two independent atomics (bid, ask) let a reader load the NEW bid and OLD ask →
     a torn snapshot (invariant ask>bid violated), even though each access is
     atomic. Guard multi-field invariants as one unit. A seqlock: the writer bumps
     a version to odd before writing and even after; a reader snapshots the
     version, reads, re-reads — retrying if it changed or was odd. Readers take no
     lock and never write shared memory, so they never block the writer.

## Day 11 — Dining Philosophers (Deadlock-Free)
- Q: Why does the naive "pick up left fork then right fork" table deadlock?
  A: If all five grab their left fork at the same instant, every fork is held and
     every philosopher waits for the right fork a neighbor holds. All four Coffman
     conditions hold at once (mutual exclusion, hold-and-wait, no preemption,
     circular wait) → no progress.

- Q: How does resource ordering break the deadlock, and which condition does it attack?
  A: Number the forks and always lock the lower-numbered fork first. It breaks
     CIRCULAR WAIT — a cycle needs someone grabbing high then waiting on low while
     another does the reverse. Philosopher 4 (forks 4 and 0) grabs fork 0 first;
     that asymmetry saves the table.

- Q: How do std::scoped_lock and try_lock+backoff each avoid deadlock, and which condition do they break?
  A: Both break HOLD-AND-WAIT. scoped_lock(m1,m2) locks both as one all-or-nothing
     step (std::lock's back-off dance), so you never hold one while blocked on the
     other — order-independent, the idiomatic default. try_lock+backoff takes the
     first fork, TRIES the second; on failure it puts the first down, yields, and
     retries — never blocking while holding a fork.

- Q: Deadlock-free isn't starvation-free — how does an arbitrator fix both?
  A: A counting_semaphore seating at most N-1 philosophers at once. With one seat
     always empty at least one philosopher can always get both forks, so even naive
     left-then-right can't deadlock (a cycle needs all N seated), and no one waits
     indefinitely because a seat frees on every meal — bounded waiting.

## Day 12 — Print In Order (LeetCode 1114)
- Q: Why can't you rely on thread launch order to get "firstsecondthird"?
  A: The OS may schedule the threads in any order; launch order ≠ run order.
     Ordering must be enforced INSIDE the shared object via synchronization, never
     assumed from how threads were spawned. Without coordination the output is a
     coin flip.

- Q: How does the CV + guarded turn variable enforce the ordering?
  A: A `stage_` int (invariant: monotonically 1→2→3) guarded by a mutex. first()
     runs immediately and sets stage_=2; second() does `wait(lock, stage_==2)` then
     sets 3; third() waits for 3. The predicate loop absorbs spurious wakeups; the
     mutex protects stage_; notify wakes the sleeper.

- Q: How does promise/future sequence the threads without a mutex or turn variable?
  A: first() fulfills promise p12 (set_value); second() blocks on future f12.get()
     until then, then fulfills p23; third() blocks on f23. The future IS the
     happens-before edge — fulfilling the promise releases the waiter, no shared
     lock needed.

- Q: State the one-shot, single-consumer semantics of std::future.
  A: get() may be called exactly once (it moves the value out, leaving the future
     with valid()==false); the matching promise may be fulfilled exactly once (a
     second set_value throws future_error). Futures aren't reusable, only movable —
     build a fresh promise/future per run.

## Day 13 — Fizz Buzz Multithreaded (LeetCode 1195)
- Q: How do four threads coordinate around one counter so exactly one prints per number?
  A: One shared `current_` (the number about to print) guarded by a mutex, plus one
     CV all four sleep on. Each thread's predicate is "done OR it's my turn for
     current_". Exactly one predicate is true per value, so exactly one wakes,
     prints, increments current_, and re-notifies; the others re-check and re-sleep.

- Q: Show precisely why notify_one deadlocks here and notify_all does not.
  A: Say current_=3 (a fizz turn); fizz, buzz, fizzbuzz are asleep. notify_one may
     wake BUZZ, whose predicate (3%5!=0) is false, so it re-waits without notifying
     anyone. Now all four sleep with no pending wakeup → permanent deadlock, even
     though fizz was ready. notify_all wakes all; only fizz's predicate is true, so
     fizz runs and the spurious wakers re-sleep.

- Q: What's the rule about notify_one vs notify_all with per-thread predicates?
  A: With a single CV and HETEROGENEOUS (different) per-thread predicates, use
     notify_all — notify_one can wake a thread whose predicate is false, which
     re-sleeps and stalls the system. notify_one is only safe when every waiter is
     interchangeable.

- Q: How do the four threads terminate cleanly?
  A: Let current_ exceed n; every thread's predicate also admits a "done" branch
     (done_() = current_ > n_), so when current_>n each wakes, sees done, returns,
     and can be joined.

## Day 14 — Print Zero Even Odd (LeetCode 1116)
- Q: How does the CV state machine model the strict 0,1,0,2,0,3... alternation?
  A: A shared enum `turn_` in {ZERO, ODD, EVEN} names whose move it is, plus a
     counter `num_`. zero() waits for turn_==ZERO, prints 0, sets turn_ to ODD or
     EVEN by parity of num_; odd()/even() wait their turn, print num_, increment,
     hand turn_ back to ZERO. The mutex protects {turn_, num_}; turn_ names exactly
     one runnable thread.

- Q: In the semaphore version, why does routing a wake to 1-of-3 threads need 3 channels, not 2?
  A: Each binary_semaphore is one permit CHANNEL addressing one specific sleeper.
     To wake exactly ONE of three threads you need one channel per waiter
     (zeroSem, oddSem, evenSem). Two channels can't address three distinct
     sleepers. The CV version instead uses a shared turn_ predicate to do the
     routing.

- Q: In the semaphore solution, what role does the zero thread play?
  A: zero is the pacemaker: it starts holding the only live permit, prints 0, then
     releases odd's OR even's permit by the parity of the next number. Each number
     thread releases zero's permit back when done, so control ping-pongs zero →
     number → zero.

- Q: When is the semaphore version simpler/lower-latency than the CV version, and when is the CV better?
  A: Prefer the semaphore for a FIXED hand-off with no data-dependent predicate to
     evaluate under a lock (exactly this alternation): a release/acquire pair is one
     kernel-assisted signal — no mutex, no predicate re-check. Prefer the CV when
     the wake condition is complex or many threads share one predicate.

## Day 15 — A Fixed-Size Thread Pool
- Q: Why use a thread pool instead of one std::thread per task?
  A: Thread creation costs microseconds and thousands of kernel threads thrash the
     scheduler. A pool creates N long-lived workers once and feeds them short tasks
     through a shared queue — decoupling "how much work exists" from "how many
     threads run it". It's producer/consumer where submit() callers are producers
     and workers are consumers.

- Q: How does a task's return value AND its exception get back to the caller?
  A: submit() wraps the callable in std::packaged_task<R()>, which stores whatever
     the function returns or throws into an associated std::future<R>. The caller's
     future.get() blocks until the worker runs it, then hands back the value or
     RE-THROWS the exception across the thread boundary. packaged_task is move-only,
     so it's held in a shared_ptr to fit a copyable std::function.

- Q: Contrast drain vs cancel shutdown, and why must you never detach the workers?
  A: Drain finishes every queued task first; cancel drops the pending queue and
     keeps only what's already running. Both set stopping_ under the mutex,
     notify_all so parked workers re-check, then JOIN every worker. Detaching leaks
     threads and risks touching freed pool state after main returns.

- Q: How does a bounded queue add backpressure to submit()?
  A: With a positive capacity, submit() waits on a not_full CV until a slot frees,
     so a fast producer blocks instead of growing the queue without bound (an
     unbounded queue is an OOM waiting to happen). Observed depth never exceeds
     capacity.

## Day 16 — A Reusable Blocking Queue
- Q: What is a blocking queue, and what is the busy-wait bug it fixes?
  A: A FIFO where pop() on an empty queue BLOCKS the caller until an item arrives.
     The busy-wait bug: a pop() that spins checking "is it empty?" burns 100% of a
     core doing zero work. The fix: cv.wait(lock, pred) atomically releases the
     mutex and sleeps (0% CPU) until a producer's notify.

- Q: What must pop() return after close() to be safe, and how does that give clean end-of-stream?
  A: After close(), pop() first DRAINS remaining items, then returns std::nullopt.
     close() flips a flag under the lock and notify_all()s both CVs. Consumers loop
     `while (auto v = q.pop())` and exit cleanly on nullopt — no lost items and no
     poison-pill bookkeeping. push() after close returns false.

- Q: What makes this queue linearizable, and what provides it?
  A: Each operation appears to take effect atomically at one instant — its
     linearization point — a single statement under the mutex: push's is
     queue_.push, pop's is queue_.pop, close's is closed_=true. The mutex serializes
     those points into one total order matching real time, so an observer can't
     distinguish it from an atomic queue.

- Q: How does try_pop differ from pop, and why is it useful?
  A: try_pop never blocks: it returns nullopt immediately if no item is available
     (whether open-and-empty or closed-and-empty), whereas pop blocks until an item
     arrives or the queue is closed-and-drained. try_pop suits a caller that wants
     to do other work rather than wait.
