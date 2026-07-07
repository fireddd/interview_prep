# Recall — Concurrency Week 2: Classic Problems

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week2_classic_problems`.

## Day 11 — The Producer-Consumer Problem
- Q: In the lock+condition solution, what exactly does each side wait on and who wakes it?
  A: Producers wait while the buffer is FULL; consumers wait while it is EMPTY.
     After a producer appends it notifies (waking a waiting consumer); after a
     consumer pops it notifies (waking a waiting producer). Both use while-loops
     to re-check the predicate.
- Q: A plain list with no lock "seems to work" — what two concrete failures does it hide?
  A: Lost items (two producers write the same slot / interleaved append) and
     IndexError crashes (a consumer pops after checking non-empty, but another
     consumer already took the last item). The check and the mutation aren't
     atomic.
- Q: Why is `maxsize` on a queue not optional in production?
  A: It enforces back-pressure. Without a bound, a fast producer outruns
     consumers and grows the queue until memory is exhausted. A bounded queue
     blocks the producer, coupling its rate to the consumers'.
- Q: How do poison pills shut the system down cleanly, and what's the counting rule?
  A: Producers enqueue a sentinel value; a consumer that sees it exits. You must
     send ONE pill per consumer so every consumer receives its own signal (they
     don't get re-queued once consumed).

## Day 12 — The Readers-Writers Problem
- Q: Why is a plain mutex a poor solution to readers-writers?
  A: It serializes readers unnecessarily — only one reader at a time — even
     though concurrent reads are safe. The whole point is to allow parallel
     reads and only make writes exclusive.
- Q: Readers-preference: what's the mechanism and its fatal flaw?
  A: The first reader locks out writers; readers never block each other and only
     the last reader releases the write lock. Flaw: a continuous stream of
     readers means the write lock is never released -> writers starve forever.
- Q: Writers-preference: what does it change, and what new starvation appears?
  A: Once a writer is waiting, new readers are blocked from entering — so the
     writer gets served promptly. Trade: if writes are frequent, readers can now
     starve.
- Q: How does the fair (turnstile) solution avoid starving either side?
  A: A FIFO gate/turnstile that every thread must pass through serves readers
     and writers in arrival order, so neither side can monopolize the resource.
- Q: When does an RWLock actually pay off over a plain lock?
  A: Only when reads vastly outnumber writes AND each read is slow enough
     (I/O, network, heavy compute) that overlapping reads is a real win. For
     cheap reads the RWLock bookkeeping can cost more than it saves.

## Day 13 — The Dining Philosophers Problem
- Q: Why does the naive "grab left fork then right fork" deadlock?
  A: If every philosopher grabs their left fork simultaneously, all hold one and
     wait for the other — satisfying all four Coffman conditions, with circular
     wait around the table.
- Q: How does lock ordering fix it, and why is it the preferred solution?
  A: Always acquire the lower-numbered fork first. This imposes a global order,
     so circular wait is impossible. It's zero-overhead, simple, and predictable
     — the go-to whenever resources have a natural ordering.
- Q: How does the "at most N-1 diners" semaphore fix deadlock, and what's the cost?
  A: A semaphore capping seated diners at N-1 guarantees at least one
     philosopher can always get both forks — breaking circular wait by
     preventing full participation. Cost: max concurrency drops by one slot.
- Q: Try-lock-with-timeout breaks which Coffman condition, and what must you add to it?
  A: It breaks hold-and-wait: grab the first fork, try the second with a
     timeout, and if it fails release the first and retry. You must add random
     backoff, or all philosophers retry in lockstep -> livelock.

## Day 14 — Print In Order (LeetCode 1114)
- Q: What is the simplest primitive for one-shot sequencing, and how is it wired?
  A: threading.Event. Each predecessor sets its event; the successor waits on it
     before running. For "first, second, third": second waits on event1, third
     waits on event2.
- Q: For N threads that must run in strict order, how many sync objects and what's the per-thread protocol?
  A: N-1 objects (Events or Semaphores). Thread i waits on gate[i-1], does its
     work, then sets gate[i]. Thread 0 runs immediately. O(N) objects, O(1) sync
     per thread.
- Q: How does a Semaphore(0) serve as an ordering gate here?
  A: It starts with no permits, so acquire() blocks the successor until the
     predecessor calls release(). Minimal overhead and widely portable — a bare
     "go" signal between two steps.
- Q: When would you reach for a condition variable instead of an Event for ordering?
  A: When ordering depends on a shared predicate like a step counter rather than
     a simple one-shot signal — CVs express "wait until state == k" flexibly, at
     the cost of more ceremony.

## Day 15 — Print FooBar Alternately (LeetCode 1115)
- Q: What is the cleanest primitive for strict turn-taking between two threads, and the initial values?
  A: Two semaphores: sem_a(1), sem_b(0). Foo acquires sem_a, prints, releases
     sem_b; Bar acquires sem_b, prints, releases sem_a. Clean ping-pong; only
     one can ever be runnable at a time.
- Q: Events can alternate too — what extra step do they require that semaphores don't?
  A: You must explicitly clear() the event after each use to reset it for the
     next cycle. Semaphores self-reset via the acquire/release count, so
     alternation needs no manual reset.
- Q: How does the two-semaphore turn pattern generalize to K threads in fixed rotation?
  A: Use K semaphores; sem[0]=1, rest=0. Thread i does: acquire(sem[i]) -> work
     -> release(sem[(i+1) % K]). The single initial permit circulates around the
     ring, enforcing the rotation.
- Q: Why doesn't a Barrier alone guarantee who prints first?
  A: A barrier only guarantees both threads REACH the rendezvous before either
     proceeds — it doesn't order them. You still need a lock + ordering rule to
     decide who goes first after the barrier releases.

## Day 16 — FizzBuzz Multithreaded (LeetCode 1195)
- Q: What single invariant must every solution to FizzBuzz-Multithreaded preserve?
  A: Exactly one of the four threads acts for each value of i, and the values
     are processed in order — so the emitted sequence is identical to
     single-threaded FizzBuzz.
- Q: In the condition-variable approach, what does each thread's while-loop predicate encode, and what's the downside?
  A: All threads share one counter + one CV; each while-loops until "it's my turn
     AND this number belongs to me," then increments and notify_all(). Downside:
     thundering herd — all four wake on every step, but only one proceeds.
- Q: How does the Events approach eliminate the thundering herd?
  A: A coordinator sets exactly ONE event per step (the right worker's). Each
     worker waits only on its own event, so there are no spurious wakeups — but
     it needs a dedicated coordinator thread.
- Q: Which earlier primitive pattern is the CV solution reusing?
  A: The same while-loop guard around a predicate from condition variables — the
     predicate here just happens to be "is it my turn and is this number mine?"

## Day 17 — Zero Even Odd (LeetCode 1116)
- Q: What makes Zero-Even-Odd an ASYMMETRIC three-way hand-off?
  A: ZERO must run between every number, and after printing 0 it must pick ODD
     or EVEN based on the next value's parity. It's not a fixed rotation — the
     branch depends on the number.
- Q: Set up the semaphore solution: initial values and the hand-off cycle.
  A: sem_zero=1 (ZERO first), sem_odd=0, sem_even=0. ZERO prints 0 then releases
     sem_odd or sem_even depending on parity; that number thread prints, then
     releases sem_zero to hand control back to ZERO.
- Q: How does the condition-variable solution model the same thing differently?
  A: One lock + a turn/state variable. Each thread waits for its turn, does its
     work, advances the state, and notifies. More verbose but the state machine
     is explicit and easy to reason about.
- Q: How do the solutions handle n=1 (a thread with no work)?
  A: The thread with nothing to do (e.g. EVEN when n=1) simply runs its loop
     zero times and exits immediately — the semaphore/turn logic never routes
     control to it.

## Day 18 — Building H2O (LeetCode 1117)
- Q: Why does H2O need BOTH a counting primitive and a synchronization primitive — what does each alone miss?
  A: Semaphores COUNT how many of each type may enter (enforce 2H:1O) but don't
     make the trio proceed together. A barrier SYNCS release (all three go at
     once) but doesn't enforce composition. You need both.
- Q: Give the clean H2O recipe and what each piece guarantees.
  A: Semaphore(2) for H, Semaphore(1) for O, Barrier(3). The semaphores admit
     exactly 2 hydrogens + 1 oxygen; the barrier makes all three rendezvous
     before any bonds; after the barrier the semaphores are released for the
     next molecule.
- Q: In the condition-variable version, why is notify_all() required?
  A: You can't predict which waiting thread TYPE (H or O) should wake to
     complete the next molecule, so you wake all and let each re-check its
     predicate; targeted notify() could wake the wrong type and stall.
- Q: What's the generalization of the H2O pattern to any fixed-ratio grouping?
  A: For k threads of type A + m of type B, use Semaphore(k) + Semaphore(m) +
     Barrier(k+m). Any fixed-ratio "chemical formula" maps to Semaphore(ratio)
     per type plus one Barrier(sum).
- Q: Why is passing a few tests never enough to trust a concurrency solution?
  A: Scheduling is nondeterministic, so a bug may only surface under specific
     interleavings. You must stress-test with many threads AND programmatically
     validate invariants (every group of 3 has exactly 2H + 1O).
