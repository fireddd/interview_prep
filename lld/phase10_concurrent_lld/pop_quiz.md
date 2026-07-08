# Pop Quiz — Low-Level Design, Phase 10: Concurrent LLD

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech blocking_queue`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Thread-Safe Bounded Blocking Queue — `day_76_blocking_queue.py`
1. What is the core hazard, and why can't you just wrap `queue.Queue`?
2. Why ONE lock with TWO conditions (`_not_full`, `_not_empty`) rather than two locks?
3. Why must a waiter re-check its predicate in a `while` loop, never a bare `if`?
4. What are the two invariants (bounds and conservation) the design must hold?
5. On a `put()`, which condition do you signal, and `notify()` one waiter or `notify_all()`?
6. How do you implement `put(timeout=t)` correctly across repeated spurious wakeups?
7. Why is blocking on a condition (releasing the lock) strictly better than busy-waiting?
8. What happens to threads blocked in `put`/`get` when the queue is `close()`d?

## Thread-Safe LRU Cache (Lock Striping) — `day_77_thread_safe_lru_cache.py`
1. Why does `get()` need the WRITE lock, not just a read lock?
2. What is lock striping / sharding, and what contention win does it buy?
3. How is a key routed to a shard, and why does that guarantee no lock-ordering / deadlock concern?
4. What corruption happens if the lookup and the recency-promotion aren't one atomic critical section?
5. Why is a real reader/writer lock a poor fit for this cache specifically?
6. What is the size invariant, and what structural invariant links the dict and the recency order?
7. How is per-shard capacity set so total size <= capacity holds by construction?
8. Which `OrderedDict` operations give you O(1) get/put with eviction?

## Thread Pool / Executor — `day_78_thread_pool.py`
1. What is shared between submitters and workers, and what invariant must the task queue hold?
2. Why guard the task queue with a `Condition` rather than a bare `Lock`?
3. How does a `Future` hand its result to waiters race-free, and what primitive guards it?
4. A submitted task raises. What must happen to the worker, and where does the exception go?
5. `shutdown(wait=True)` vs `shutdown(wait=False)` — what does each do to the backlog and workers?
6. How does the poison-pill sentinel scheme signal shutdown, and where are pills placed for each mode?
7. Why must the `_shutdown` flag and the queue state be read/written under the SAME lock?
8. Why does `Future.result()` re-raise the captured exception instead of returning it?

## Bounded Connection Pool — `day_79_connection_pool.py`
1. State the full invariant: how do `available`, `in_use`, `total`, and `size` relate, and where can a given connection be?
2. Why a single `Condition` guarding both the idle set and the leased count, moved atomically?
3. When the pool is exhausted, how does `acquire()` wait, and why never spin?
4. Why does `release()` call `notify()` (one waiter) rather than `notify_all()`?
5. How does the `lease()` context manager guarantee no leaked connection even if the caller raises?
6. A chosen connection is broken (`is_valid()` False) — what happens on `acquire`, and under which lock?
7. How do you compute a correct shrinking deadline for `acquire(timeout)` across spurious wakeups?
8. Why a `Condition` rather than a bare `Semaphore` for this problem?

## Deadlock-Free Money Transfer — `day_80_deadlock_free_transfer.py`
1. Show the exact deadlock: two threads, opposite-direction transfers on the same pair. What happens?
2. Name the four Coffman conditions; which three do locks give you inherently, and which do you deny?
3. What is global lock ordering, and why does it make a wait-for cycle impossible?
4. Why does a transfer hold BOTH account locks for the whole debit+credit?
5. What are the three invariants (conservation, no-negative, no-deadlock)?
6. Why lock in ascending account id rather than argument (source, dest) order?
7. How is the `_accounts` registry lock scoped relative to the per-account locks during a transfer?
8. How does `total()` get a consistent snapshot across all accounts?

## Read-Write Lock + Config Registry — `day_81_read_write_lock.py`
1. What does a read-write lock allow that a plain `Lock` doesn't, and when is it worth it?
2. What is writer starvation, and how does writer preference bound the writer's wait?
3. What three pieces of bookkeeping does the RW-lock track, and what single primitive guards them?
4. State the mutual-exclusion invariant: what combinations of readers/writers are legal at any instant?
5. Under writer preference, what must a new reader do when a writer is waiting?
6. What is the "no torn reads" invariant, and how does `update(mapping)` satisfy it?
7. Why can this RW-lock never deadlock?
8. Why re-check the predicate in a `while` loop after `notify_all`?

## Parallel DAG Task Executor — `day_86_parallel_dag_executor.py`
1. What makes a task "ready," and how do independent ready tasks run in parallel up to N?
2. Why is decrementing a task's indegree a read-modify-write that MUST be atomic across workers?
3. Describe the lost-wakeup race if two dependencies finish at once without proper locking.
4. When a task FAILS, what happens to everything transitively downstream, and why never run it?
5. What are the shared structures (`_ready`, `_indegree`, `_running`, `_remaining`) and what one primitive guards them?
6. How does the executor enforce max-concurrency N?
7. When and how do idle workers and `run()` wake up and exit cleanly?
8. Why are cycles rejected at submission time rather than detected at run time?

## Thread-Safe Rate Limiter — `day_87_thread_safe_rate_limiter.py`
1. What is the single most important interview point — the race that over-admits past the limit?
2. Why must the "is there capacity?" check and the "consume it" act be ONE atomic step?
3. Token bucket vs sliding-window log — how does each decide `allow()`?
4. Why per-key locks instead of one global lock, and how briefly is the registry lock held?
5. What race can create TWO limiters for one new key, and how do you prevent it?
6. Why must time come from an INJECTED clock, never `time.time()` inside the limiter?
7. How does the token bucket refill "lazily," and what caps tokens at capacity?
8. What is the per-key isolation invariant?

## Optimistic vs Pessimistic Concurrency Control — `day_88_optimistic_vs_pessimistic_store.py`
1. What is the lost-update bug in a naive `values[key] = values[key] + delta` under threads?
2. Pessimistic strategy: what is locked, and for how long across the read-modify-write?
3. Optimistic strategy: what does it read without a lock, and what is the atomic compare-and-swap doing?
4. In the optimistic path, why is the tiny lock held ONLY for the compare+swap, not across the compute?
5. What is the correctness invariant both paths must satisfy after T threads each add +1 N times?
6. State the tradeoff: which strategy wins under HIGH contention vs LOW contention, and why?
7. What is the failure risk of each — deadlock vs retry storms — and how does each arise?
8. What guarantees the optimistic retry loop makes progress (won't spin forever)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Thread-Safe Bounded Blocking Queue
1. N producers and M consumers share one buffer; you must block a producer while full and a consumer
   while empty, losing/duplicating nothing under any interleaving. You hand-wire mutex + condition
   variables because the wait/notify IS the skill under test — `queue.Queue` hides exactly that.
2. The emptiness/fullness CHECK and the buffer MUTATION must be one atomic critical section. Both
   conditions wrapping the SAME lock means "there's space" and "I enqueued" can't be split by another
   thread; two separate locks would let the size check and the write interleave.
3. A `notify` wakes a waiter but doesn't guarantee the predicate still holds — spurious wakeups and
   thundering-herd/lost-wakeup races mean another thread may have consumed the slot first. `while`
   re-checks after every wake; a bare `if` acts on a stale condition and corrupts the buffer.
4. BOUNDS: at every observable moment `0 <= size <= capacity` — no write into a full buffer, no read
   from an empty one. CONSERVATION: every successfully `put()` item is `get()` exactly once — no loss,
   no duplication.
5. A `put()` signals `_not_empty` (it just added an item, so wake a consumer); a `get()` signals
   `_not_full`. `notify()` the OPPOSITE side's single waiter — one is enough and avoids a thundering
   herd. On `close()` you `notify_all`.
6. Compute an absolute deadline once; loop `while full: remaining = deadline - now; if remaining <= 0:
   return False; _not_full.wait(remaining)`. The shrinking timeout across repeated spurious wakeups
   ensures you block at most the total `t`, then report failure rather than hang.
7. Busy-waiting spins the CPU while holding/re-taking the lock, starving the very threads that would
   make the predicate true. Blocking on the condition RELEASES the lock and parks the thread until
   signalled — zero CPU, and the other side can make progress.
8. They wake (the close path `notify_all`s), see the closed flag, and stop: producers get a rejection;
   consumers drain any remaining items, then get a sentinel/failure. No thread stays blocked forever.

## Thread-Safe LRU Cache (Lock Striping)
1. A hit PROMOTES the key to most-recently-used — that's a mutation of the recency order. So a "read"
   is really a write; a shared/read lock would let two hits interleave and corrupt the order.
2. Split the cache into N independent shards, each an LRU with its OWN lock; route keys by hash.
   Threads touching different shards never block each other, cutting lock contention ~N-fold.
3. `hash(key) % num_shards` — a given key always maps to the same shard, so it's always guarded by the
   same lock. There is NO cross-shard operation, so no thread ever holds two shard locks — no lock
   ordering, no deadlock.
4. If the lookup and the `move_to_end` aren't atomic, two threads interleave mid-move on the
   `OrderedDict` and corrupt its linked-list nodes — a `RuntimeError` or a lost node / disagreeing
   structure.
5. Because `get()` mutates recency, "reads" are actually writes, so a reader/writer lock (which lets
   readers share) buys almost nothing here — nearly every operation needs exclusive access. Sharding
   is the real concurrency win.
6. SIZE: `size <= capacity` at every observable moment, per shard AND in total. STRUCTURAL: the value
   map and the recency order never disagree — every key in the dict is in the order and vice-versa.
7. Per-shard capacity is `capacity // shards`; total capacity is the sum, so total size <= capacity
   holds by construction.
8. `move_to_end(key)` to promote on hit, `popitem(last=False)` to evict the LRU key — both O(1) on an
   `OrderedDict`, giving O(1) get/put.

## Thread Pool / Executor
1. The shared task queue between submitters (producers) and workers (consumers). INVARIANT: each
   submitted task is handed to exactly one worker and runs exactly once — none lost, none run twice.
2. A `Condition` lets idle workers SLEEP (zero busy-wait) and wake the instant work OR a shutdown
   signal arrives; a bare `Lock` would force spinning to discover new work.
3. Each `Future` has its own `Event` (`_finished`): the single worker fills `_value`/`_exception`,
   THEN calls `set()`; `result()` blocks on `wait()`. The Event is a race-free one-shot hand-off from
   the one producer-of-result to any number of waiters.
4. The worker CATCHES the exception, stores it in that task's Future, and keeps pulling tasks — one bad
   task must never remove a worker from the pool. `result()` later re-raises it to the caller.
5. `wait=True`: stop accepting work, let the QUEUED backlog finish, then join workers. `wait=False`:
   stop accepting work, DISCARD the pending backlog, and stop workers as soon as they finish their
   current task.
6. Enqueue one poison-pill sentinel PER worker; a worker that pops a pill exits. `wait=True`: pills go
   AFTER the backlog (so it drains first). `wait=False`: clear the backlog and put pills at the FRONT.
7. Otherwise there's a "checked shutdown, then the queue changed" window — a worker could see "not
   shut down," a submitter could flip the flag, and state diverges. Same lock makes the decision and
   the queue mutation atomic together.
8. So the caller sees the SAME failure they'd get from a direct call — re-raising preserves normal
   exception semantics and stack context; silently returning the exception object would let bugs pass
   unnoticed.

## Bounded Connection Pool
1. At all times `available + in_use == total`, `in_use <= size`, and a given connection object is in AT
   MOST ONE place — either idle in the pool or leased to exactly one thread, never both and never to
   two threads.
2. The idle set and the leased count must move as a PAIR — a lease decrements idle and increments
   in_use in one step. A single `Condition` guarding both means the invariant can never be OBSERVED
   broken between the two mutations.
3. `acquire()` calls `_cond.wait(timeout)` in a predicate re-check loop until a connection frees up; it
   never spins. `release()` calls `notify()` to wake a waiter. Blocking parks the thread at zero CPU.
4. Freeing ONE connection can satisfy only ONE waiter, so `notify()` wakes exactly one — waking all
   (`notify_all`) would create a thundering herd where all but one re-check, find nothing, and sleep
   again.
5. `with pool.lease() as conn:` yields the connection and its `__exit__` ALWAYS calls `release()` —
   whether the block returns normally or raises — so a connection is never leaked on an exception path.
6. Under `_cond` during `acquire`: discard the dead connection, build a replacement via `factory()`,
   and account for it (adjust totals) BEFORE releasing the lock, so callers never receive a dead conn
   and the invariant stays intact.
7. Compute an absolute deadline once; each loop iteration waits `deadline - now`, re-checks the
   predicate on wake, and returns None/raises when `now >= deadline`. The shrinking timeout survives
   spurious wakeups without extending the total wait.
8. A `Condition` also lets you validate/replace a broken connection and compute the shrinking deadline
   WITHIN the same lock hold; a bare `Semaphore` only counts permits and can't do that
   check-and-replace atomically.

## Deadlock-Free Money Transfer
1. Thread 1 `transfer(A,B)` locks A then waits for B; thread 2 `transfer(B,A)` locks B then waits for
   A. Each holds what the other needs and neither yields — a circular wait, the program hangs.
2. Mutual exclusion, hold-and-wait, no preemption, and CIRCULAR WAIT. Locks give the first three
   inherently; you DENY circular wait by imposing a total order on lock acquisition.
3. Every transfer acquires the two per-account locks in one canonical order (ascending account id),
   regardless of who is source/dest. A cycle would require some thread holding a HIGHER id while
   waiting on a LOWER one — which by the rule never happens — so no cycle, no deadlock.
4. The debit and credit must be atomic as a pair; holding both locks for the whole read-modify-write
   means no other thread can observe or interleave a half-done transfer (money debited but not yet
   credited).
5. CONSERVATION: the sum of all balances is unchanged by a transfer (money moved, never created/
   destroyed). NO-NEGATIVE: no balance drops below zero; an underfunded transfer doesn't partially
   execute. NO-DEADLOCK: the system always makes progress and terminates.
6. Argument order is (source, dest), which flips between the two adversarial threads — the exact cause
   of the cycle. Ascending id is a STABLE total order independent of direction, so both threads grab
   the same lock first.
7. `_registry_lock` guards the `_accounts` map for structural changes and is used for the brief
   lookup, then RELEASED before taking the per-account locks — so the registry lock is never held
   while waiting on account locks (no extra lock in the ordering).
8. `total()` acquires the account locks in the canonical order and sums — reading a consistent
   snapshot where no transfer is mid-flight, so the sum is coherent (no torn/double-counted balance).

## Read-Write Lock + Config Registry
1. It lets MULTIPLE readers hold the lock simultaneously (shared mode) OR exactly one writer alone
   (exclusive), never both. Worth it when reads vastly outnumber writes and concurrent reads are safe
   — a plain `Lock` would needlessly serialize those reads.
2. Writer starvation: a steady stream of overlapping readers keeps the lock in shared mode forever and
   a waiting writer never gets in. Writer preference makes NEW readers block once a writer is waiting,
   bounding the writer's wait to "until the current batch of active readers drains."
3. `_readers` (count of active readers), `_writer_active` (bool), and `_writers_waiting` (count of
   blocked writers) — ALL guarded by a single `threading.Condition` (`_cond`).
4. At any instant: (readers active, no writer) OR (one writer, no readers) OR (idle). A writer never
   overlaps any reader or any other writer.
5. It must BLOCK and queue behind the waiting writer, even though readers are currently active — this
   is what prevents the reader stream from postponing the writer indefinitely.
6. NO TORN READS: a reader observes only fully committed values. `update(mapping)` applies the WHOLE
   mapping under ONE write lock, so it's never visible half-applied and a `snapshot()` returns a
   coherent whole-map view, never mixed pre/post state.
7. It uses exactly ONE lock (inside the Condition); a single lock can't form a lock-ordering cycle
   against itself. Threads only ever BLOCK on the Condition and are always eventually notified when a
   reader leaves or a writer exits — so there's always progress.
8. `notify_all` wakes everyone but only one predicate may now hold (e.g. one writer can proceed);
   re-checking in a `while` guards against spurious wakeups and lost races so a thread doesn't proceed
   on a stale condition.

## Parallel DAG Task Executor
1. A task is READY once ALL its dependencies have SUCCEEDED (indegree hits 0). It's appended to
   `_ready`; up to N workers pop from `_ready` and run independent ready tasks concurrently.
2. Decrementing indegree is read-modify-write; if two deps of the same task finish at once and both
   read "1", both could decrement to 0-ish and NEITHER (or both) enqueue the successor — a lost
   wakeup or double-run. Doing it under `_cv`'s lock serializes the decrement so exactly one thread
   sees the 1→0 transition.
3. Two workers each finish a dependency of task X simultaneously. Unlocked, both read indegree=1, both
   write 0, and each thinks the OTHER will enqueue X — so X is never enqueued and the DAG stalls (or
   both enqueue and X runs twice).
4. Every task transitively downstream of a FAILED (or SKIPPED) task is marked SKIPPED and never runs —
   because its dependency did not SUCCEED, so its precondition can never be met; running it would use
   missing/invalid inputs.
5. `_ready` (dependency-satisfied tasks), `_indegree` (unfinished-dep counts), `_running` (tasks
   executing now), and `_remaining` (tasks not yet terminal) — all guarded by a single
   `threading.Condition` `_cv`'s lock, so bookkeeping and successor enqueue mutate atomically.
6. Invariant `0 <= _running <= N`; a worker only pops from `_ready` when `_running < N`, incrementing
   at dispatch and decrementing at completion, both under `_cv`.
7. When `_remaining` reaches 0 the DAG is complete; the completing worker `notify_all`s, and idle
   workers plus `run()` wake, see done, and exit — no worker is left alive after `run()` returns.
8. A cycle means a set of tasks can NEVER reach indegree 0, so it would hang forever at run time.
   Rejecting at submission (`ValueError`) fails fast and cheaply instead of deadlocking mid-execution.

## Thread-Safe Rate Limiter
1. WITHOUT a lock, two threads can both observe the same available token and BOTH proceed, admitting
   past the limit — the check-then-act race. Closing that race is the whole exercise.
2. If the check and the consume are separate, a second thread can slip its check between your check and
   your decrement and also admit on the last token. One atomic step under the SAME lock hold means the
   total admitted in any window never exceeds the limit.
3. TOKEN BUCKET: hold up to `capacity` tokens, refill `refill_rate`/sec; `allow()` consumes 1 if
   available (allows bursts up to capacity). SLIDING-WINDOW LOG: keep timestamps of recent requests,
   evict any older than the window, admit iff the count in the trailing window is `< limit`.
4. Different keys are independent, so per-key locks let requests for different users run in PARALLEL; a
   single global lock would serialize the whole service. The registry lock is held only for the brief
   get-or-create, never while running the limiter logic.
5. If two threads first touch the same NEW key at once, each could create a limiter — two limiters each
   admit `limit`, doubling the real limit. Prevent with a registry-level lock around the get-or-create
   so exactly one limiter exists per key.
6. So tests are DETERMINISTIC: a `FakeClock` can fix and advance time, making the admitted count
   exactly the capacity provably, regardless of thread interleaving. Real `time.time()` would make the
   count depend on timing and flake.
7. On each `allow()`, compute elapsed since `_last_refill` and add `elapsed * refill_rate` tokens
   (lazy, no background thread), then `min(capacity, tokens)` caps it — tokens never exceed capacity.
8. Exhausting key "A" never affects key "B" — each key has its own independent limiter state.

## Optimistic vs Pessimistic Concurrency Control
1. Two threads read the same value, both add their delta, both write back — one write overwrites the
   other, so an update is LOST and the final total is short.
2. PESSIMISTIC: one lock PER KEY, held across the ENTIRE read-modify-write, so writers to the same key
   serialize. "Assume a conflict; lock first."
3. It reads `(value, version)` WITHOUT a lock, computes the new value, then does an atomic
   COMPARE-AND-SWAP: install the new value only if the version is UNCHANGED since the read; else RETRY.
   "Assume no conflict; detect at write time."
4. Holding the lock only for the compare+swap (not the compute) is the honest stand-in for a hardware
   CAS INSTRUCTION — reads/computes run fully in PARALLEL, and only the tiny swap moment is serialized.
5. NO LOST UPDATE: after T threads each call `add(key, +1)` N times, the final value is EXACTLY `T*N`
   for BOTH the pessimistic and optimistic paths.
6. HIGH contention -> PESSIMISTIC: it holds the lock across the write so contenders block once and each
   write applies exactly once — no wasted work, no retry storms. LOW contention / read-heavy ->
   OPTIMISTIC: retries are rare, and nothing is held while computing so parallelism is maximal.
7. PESSIMISTIC risks lock hold time and DEADLOCK if you take more than one lock (see Day 80).
   OPTIMISTIC risks RETRY STORMS / starvation when contention is high — losing threads redo their
   compute repeatedly — but it can never deadlock (it holds no lock while computing).
8. Every CAS that FAILS means some other thread's CAS SUCCEEDED — i.e. the system made progress. So the
   retry loop always converges; it can't spin forever with nobody advancing.
