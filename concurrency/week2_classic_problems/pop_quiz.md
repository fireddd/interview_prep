# Pop Quiz — Python Concurrency, Week 2: Classic Problems

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a problem's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech producer_consumer`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Producer–Consumer — `day_11_producer_consumer.py`
1. State the producer-consumer problem and what the bounded buffer buys you.
2. Why does a plain `list` with no lock break, even if it "seems to work"?
3. Besides corruption, what's the second problem with a naive lock-only solution, and how does a Condition variable fix it?
4. Write the Condition-variable producer and consumer skeleton. What are the two waits?
5. Why must you use `while` (not `if`) around `cv.wait()`?
6. What does `queue.Queue` give you, and why is it the right default in Python?
7. What is back-pressure, and how does a bounded queue provide it? What breaks without it?
8. What is the poison-pill pattern, and the one rule you must follow for N consumers?
9. Interviewer: "Design a thread-safe producer-consumer queue." What two condition variables do you name and how are they used?

## Readers–Writers — `day_12_readers_writers.py`
1. State the readers-writers problem and its two safety rules.
2. Why is a plain mutex around every access correct but wasteful?
3. In readers-preference, how does the first/last reader manage the write lock, and what goes wrong?
4. How does writers-preference work, and what's its failure mode?
5. What is the fair (turnstile) solution, and why does it prevent both starvation modes?
6. Does Python's `threading` module ship a ReadWriteLock? What does that mean for you?
7. Given the GIL, when do RWLocks actually help in Python?
8. Interviewer: "How can readers starve writers, and how do you fix it?"

## Dining Philosophers — `day_13_dining_philosophers.py`
1. State the setup: how many forks does a philosopher need, and which two?
2. Name the four Coffman conditions, and describe the exact deadlock scenario here.
3. Solution 1 — lock ordering: what's the rule, and how does philosopher 4 differ?
4. Which Coffman condition does lock ordering break?
5. Solution 2 — semaphore limit: what count, and why does N-1 guarantee progress?
6. Solution 3 — try-lock with timeout: which condition does it break, and what new hazard does it introduce?
7. What is livelock, and how do you mitigate it in the try-lock solution?
8. In production, which solution is preferred and why?

## Print in Order — `day_14_print_in_order.py`
1. State the problem: three threads, and what must the output always be?
2. What's the core happens-before relationship you must enforce, regardless of thread scheduling?
3. Sketch the Event solution with two events.
4. How does the Condition-variable solution encode ordering?
5. How do you use `Semaphore(0)` as a one-shot gate here?
6. What's awkward about using Barriers for pure ordering?
7. Generalize to N threads in order: how many sync objects, and what does thread i do?

## Print FooBar Alternately — `day_15_print_foobar.py`
1. What must the output be, and what synchronization concept does this teach?
2. Sketch the two-semaphore ping-pong solution with initial values.
3. In the Events solution, why must you `clear()` after each use — unlike semaphores?
4. How does the Condition-variable solution track whose turn it is?
5. Why do barriers "synchronize but not order," and what extra machinery do you need?
6. Generalize to K threads in round-robin: how many semaphores and what initial values?
7. What is the invariant every one of the four solutions enforces?

## FizzBuzz Multithreaded — `day_16_fizzbuzz_multithreaded.py`
1. Describe the setup: four threads doing what, producing what sequence?
2. Why does a naive "all four spin on a shared counter" approach fail?
3. What three properties must the coordination mechanism guarantee?
4. In the Condition-variable solution, why is `notify_all()` (not `notify()`) required?
5. What is the "thundering herd" here, and which solution avoids it?
6. How does the Events solution eliminate the herd, and what does it require in return?
7. What invariant proves both solutions correct regardless of scheduling?

## Zero Even Odd — `day_17_zero_even_odd.py`
1. What is the target output for n=5, and how many times does each thread run?
2. What makes this "asymmetric" three-way coordination?
3. Sketch the three-semaphore solution: initial values and the signaling chain.
4. After ZERO prints 0, how does it decide whom to wake?
5. How does the Condition-variable solution make the protocol explicit?
6. How do the ODD and EVEN threads know how many iterations to run?
7. Interviewer: "Implement three-way coordination with alternating hand-offs." Give the semaphore answer.

## Building H2O — `day_18_building_h2o.py`
1. State the problem: how many of each thread type form a group, and what must happen at the group boundary?
2. What concurrency concept does this teach?
3. Why can't a `Barrier(3)` alone solve it?
4. Why can't semaphores alone solve it?
5. Give the clean Barrier+Semaphore solution: what are the three primitives and their values?
6. What is each primitive responsible for (composition vs release)?
7. How do you validate correctness of the output programmatically?
8. Generalize: how would you build a "3 A's + 1 B" molecule?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Producer–Consumer
1. One or more producer threads generate items; one or more consumers process them; a shared bounded buffer sits between. The buffer decouples production speed from consumption speed, but introduces two coordination points: consumers must wait when it's empty, producers must wait when it's full.
2. Concurrent `append`/`pop(0)` race: an item can be lost, the internal list structure corrupted, or a consumer can `pop(0)` an empty list (IndexError). A check like `len(buffer) < MAX` followed by `append` is a TOCTOU race — another producer can fill the last slot in between. It only "works" until it doesn't; data loss is lurking.
3. Busy-waiting: with a lock alone, a consumer must spin in a loop checking whether items are available, burning CPU. A Condition variable lets the thread sleep via `cv.wait()` until notified, eliminating the spin.
4. Producer: `with cv: while len(buffer) >= MAX: cv.wait(); buffer.append(item); cv.notify()`. Consumer: `with cv: while len(buffer) == 0: cv.wait(); item = buffer.pop(0); cv.notify()`. The two waits are "buffer full" (producer) and "buffer empty" (consumer). The Condition's lock protects the buffer.
5. Spurious wakeups (and wrong-turn wakeups): a thread can wake without the condition actually being true, so it must re-check the predicate in a loop and go back to sleep if it's still false. `if` would proceed on a false condition.
6. `queue.Queue` handles all the locking, blocking on empty/full, and notification internally. `put()` blocks if full, `get()` blocks if empty, plus `task_done()`/`join()`. It's the right default in Python; the Condition version just shows what it does under the hood.
7. Back-pressure means slowing producers when consumers can't keep up. `queue.Queue(maxsize=N)` makes `put()` block once N items are buffered, forcing the producer to wait. Without it (unbounded buffer), a fast producer can grow the buffer forever and exhaust memory.
8. The producer sends a special sentinel value (the poison pill) through the buffer; a consumer that reads it shuts down. Rule: send exactly one pill per consumer — 3 consumers, 3 pills — so every consumer sees a shutdown signal and none is left blocked.
9. A bounded buffer protected by a lock with two condition variables: `not_full` (producer waits when at capacity) and `not_empty` (consumer waits when empty). Producers append and notify `not_empty`; consumers pop and notify `not_full`. Always `while`-loop around `wait()`. In Python, `queue.Queue` encapsulates exactly this.

## Readers–Writers
1. Shared data is accessed by readers (inspect only) and writers (modify). Rules: multiple readers may read simultaneously (no conflict); a writer needs exclusive access (no other readers OR writers).
2. It's correct but forces readers to queue behind each other even though concurrent reads are perfectly safe — it throws away the read parallelism the problem is designed to exploit.
3. The first reader acquires the resource lock; subsequent readers just increment a count and enter; the last reader to leave releases the resource lock. Problem: if readers keep arriving before the count hits zero, the resource lock is never released and writers wait forever — writer starvation.
4. A waiting/active writer blocks new readers (via a reader gate) so writers get priority. Failure mode: if writes are frequent, readers can starve.
5. An entry turnstile — a single lock every thread must pass through in FIFO order. A writer holds the turnstile while writing, blocking new readers, but releases it when done so queued readers get a turn. Neither side can monopolize the resource, so neither starves.
6. No. `threading` gives Lock, RLock, Condition, Semaphore, Event, Barrier — but no ReadWriteLock. You build one from a Lock plus a reader counter, or use a third-party library.
7. The GIL already serializes CPU-bound threads, so RWLocks shine when protecting I/O-bound or slow operations (DB reads, file/network access) where the read phase is genuinely concurrent and reads vastly outnumber writes.
8. In readers-preference the first reader locks out writers and subsequent readers enter freely; if new readers keep arriving the write lock is never released. Fix: once a writer is waiting, block new readers until it completes — write-preferring or fair (turnstile) scheduling.

## Dining Philosophers
1. Five philosophers around a circular table, one fork between each neighbor. To eat, a philosopher needs BOTH forks: left = `fork[i]` and right = `fork[(i+1) % 5]`.
2. Mutual exclusion (a fork is held by one philosopher), hold-and-wait (holds one fork while waiting for the other), no preemption (a fork can't be forcibly taken), circular wait (Phil i holds fork i and waits for fork i+1, forming a cycle). If all five grab their left fork simultaneously, everyone waits on a right neighbor forever — frozen.
3. Always acquire the lower-numbered fork first, regardless of side. Philosophers 0–3 grab their left (lower) fork first; philosopher 4 reaches for fork 0 before fork 4 (reversed), so 0 and 4 contend for fork 0 and the cycle can't close.
4. Circular wait — imposing a total order on resource acquisition means no cycle can form; at least one philosopher can always make progress.
5. A `Semaphore(N-1)` each philosopher must acquire before reaching for any fork, so at most 4 of 5 contend at once. With one fewer contender than resources, at least one philosopher can always get both forks. It also breaks circular wait (prevents full participation).
6. It breaks hold-and-wait: use `acquire(timeout=T)` on the second fork; if it fails, release the first fork, back off, and retry — so no philosopher holds a resource indefinitely while waiting. New hazard: livelock.
7. Livelock: all philosophers grab, fail, release, and retry in lockstep, making no progress despite not being blocked. Mitigate with random jitter/backoff in think/retry times so they desynchronize.
8. Lock ordering — it's the simplest, zero-overhead, most predictable, and works whenever resources have a natural ordering. Reserve try-lock for cases where ordering is impractical.

## Print in Order
1. Three threads print "first", "second", "third". They may start in any order, but the output must always be `first second third`.
2. A happens-before chain: "first" completes before "second" starts, "second" before "third" — enforced by synchronization objects, not by thread start order (which is nondeterministic).
3. Two events, `first_done` and `second_done`. Thread A prints "first" then `first_done.set()`; Thread B does `first_done.wait()`, prints "second", `second_done.set()`; Thread C does `second_done.wait()`, prints "third".
4. A shared step counter guarded by a Condition. Each thread does `cv.wait_for(lambda: step == my_turn)`, prints, increments `step`, then `cv.notify_all()`.
5. `Semaphore(0)` blocks on `acquire()` until another thread `release()`s it. A prints then `sem_1.release()`; B does `sem_1.acquire()`, prints, `sem_2.release()`; C does `sem_2.acquire()`, prints.
6. A barrier ensures a group of threads all reach a rendezvous point together, but it doesn't express "A before B" ordering directly — you have to chain pairs of barriers, which is awkward for pure sequencing.
7. N-1 synchronization objects (Events or Semaphores). Thread i waits on `gate[i-1]`, prints, then sets `gate[i]`. Thread 0 runs immediately. O(N) objects, O(1) sync work per thread.

## Print FooBar Alternately
1. Output must be `foobar` repeated n times (`foobarfoobar...`). It teaches turn-based synchronization: two threads take strict turns, each waiting for the other before proceeding.
2. `sem_foo = Semaphore(1)` (foo goes first), `sem_bar = Semaphore(0)` (bar waits). foo: `acquire(sem_foo)` → print "foo" → `release(sem_bar)`. bar: `acquire(sem_bar)` → print "bar" → `release(sem_foo)`. Clean ping-pong.
3. An event stays set after `set()`, so without `clear()` the next iteration's `wait()` returns immediately and the alternation collapses. Semaphores decrement on acquire, so they self-reset. Events must be explicitly cleared each cycle.
4. A shared `turn` variable ("foo"/"bar") guarded by a Condition. Each thread does `wait_for(lambda: turn == mine)`, prints, flips `turn`, and `notify()`s the other.
5. A barrier guarantees both threads reach a point together but doesn't say who prints first. You add a lock plus explicit ordering (e.g. foo must print BEFORE the barrier) to enforce which output comes first in each cycle.
6. K semaphores in a ring. `sem[0]` starts at 1, all others at 0. Thread i: `acquire(sem[i])` → print → `release(sem[(i+1) % K])`. Works for any fixed rotation.
7. "foo" always precedes "bar" within each cycle — strict alternation, verified across randomized start orders.

## FizzBuzz Multithreaded
1. Four threads: one prints "fizz" (multiples of 3, not 15), one "buzz" (multiples of 5, not 15), one "fizzbuzz" (multiples of 15), one the number (everything else). Together they must produce the standard FizzBuzz sequence in order.
2. Race on the shared counter if unprotected; even with a lock, threads can act out of turn (the number thread could run at i=15 instead of the fizzbuzz thread); and busy-waiting wastes CPU.
3. Exactly one thread acts per value of i; that thread signals the others to advance; no thread skips ahead or falls behind.
4. You can't predict which of the four threads should act next, so you must wake all of them; each re-checks its predicate in the while-loop and exactly one proceeds. `notify()` might wake the wrong single waiter and stall.
5. The thundering herd is all four threads waking on every `notify_all()` for every step, most just to re-check and go back to sleep. The Events (per-thread) solution avoids it.
6. A coordinator sets exactly one event per step, so each worker waits only on its own event and exactly one wakes — no spurious wakeups, no herd. In return it requires a coordinator thread/loop deciding which event to set.
7. The multithreaded output sequence is identical to single-threaded FizzBuzz for every n, regardless of scheduling.

## Zero Even Odd
1. For n=5: `0 1 0 2 0 3 0 4 0 5`. ZERO runs n times (once before each number), ODD runs ceil(n/2) times (1,3,5,...), EVEN runs floor(n/2) times (2,4,6,...).
2. ZERO always runs between numbers, then must choose whether to hand off to ODD or EVEN based on whether the next number is odd or even — an asymmetric, data-dependent hand-off rather than a fixed rotation.
3. `sem_zero = Semaphore(1)` (ZERO first), `sem_odd = Semaphore(0)`, `sem_even = Semaphore(0)`. ZERO: `acquire(sem_zero)` → print 0 → release `sem_odd` if next is odd else `sem_even`. The number thread prints, then `release(sem_zero)`. Ping-pong until numbers are exhausted.
4. Based on shared state — whether the current/next number `i` is odd or even, it releases `sem_odd` or `sem_even`, waking exactly the right thread.
5. A single Condition guards `turn` ("zero"/"odd"/"even") and `current`. Each thread `wait_for`s its turn, does its work, advances the state, and `notify_all()`s. The `turn` variable makes the state machine readable.
6. They compute their iteration counts up front: ODD runs `(n+1)//2` times, EVEN runs `n//2` times. A thread with no work (e.g. EVEN when n=1) simply loops zero times and exits.
7. Use three semaphores as directed signaling channels. The controller (ZERO) decides which of the two workers to wake based on shared state (odd vs even); each worker signals back to the controller after acting. Each transition is a semaphore release — a deterministic state machine with no busy-waiting.

## Building H2O
1. Exactly 2 hydrogen threads and 1 oxygen thread must synchronize (rendezvous) before ANY of them proceeds past the barrier — they're released together as one water molecule.
2. Multi-party rendezvous: N threads of different types must meet at a synchronization point before any can continue.
3. A barrier doesn't distinguish thread types — `Barrier(3)` would happily release 3 hydrogen threads with no oxygen, which isn't a valid molecule.
4. Semaphores limit how many of each type enter but don't synchronize the release — a hydrogen could proceed before the oxygen has arrived, so the group isn't actually assembled together.
5. `sem_h = Semaphore(2)`, `sem_o = Semaphore(1)`, `barrier = Barrier(3)`. H: `acquire(sem_h)` → `barrier.wait()` → `release(sem_h)`. O: `acquire(sem_o)` → `barrier.wait()` → `release(sem_o)`.
6. The semaphores control composition (how many of each type enter: 2 H, 1 O); the barrier synchronizes release (all three proceed together). Neither primitive alone suffices — you need both.
7. Check invariants programmatically: total H must be exactly 2× total O, and every group of 3 consecutive outputs must contain exactly 2 H and 1 O. Passing a few tests isn't enough — stress-test with many threads to flush out deadlocks/races.
8. Same pattern scaled to the ratio: `Semaphore(3)` for A, `Semaphore(1)` for B, and `Barrier(4)` (the sum). Any fixed-ratio grouping is `Semaphore(count per type)` + `Barrier(total)`.
