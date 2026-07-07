# Recall — Phase 10: Concurrent LLD

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase10_concurrent_lld`.

## Day 76 — Thread-Safe Bounded Blocking Queue
- Q: Why one mutex with TWO condition variables, rather than two locks or one
     condition?
  A: The single lock makes "test the size AND mutate the buffer" one atomic step
     (the monitor pattern). Two conditions give producers and consumers separate
     wait queues, so a put's notify wakes a consumer, never a sibling producer.
- Q: Why must a waiter re-check the predicate in a `while`, never a bare `if`?
  A: A woken thread may find the slot/item already stolen by another thread, or be
     woken spuriously. The while-loop just re-checks and parks again — this is what
     kills lost-wakeup and thundering-herd bugs.
- Q: On a successful put or get, whom do you notify and how many?
  A: Notify the OPPOSITE side, exactly one waiter: put -> _not_empty.notify(),
     get -> _not_full.notify(). Each op creates one unit of progress. Use
     notify_all only for a state change that concerns everyone, like close().
- Q: How are timeouts implemented without busy-spinning, and how do you test the
     queue's correctness?
  A: Compute a deadline; each loop pass recomputes `remaining` and calls
     Condition.wait(remaining), which returns early on notify or after the timeout.
     Test the INVARIANT on final state after joining: total consumed == produced,
     value-sums match, queue empty — never assert on timing/order.

## Day 77 — Thread-Safe LRU Cache
- Q: Why does get() need a WRITE lock, not just a read lock?
  A: A hit promotes the key to most-recently-used (move_to_end), so a "read" is
     really a write. That promotion must be ATOMIC with the lookup, or two threads
     interleave mid-move and corrupt the OrderedDict. A plain mutex guards every op.
- Q: What is lock striping / sharding here, and why is it deadlock-free?
  A: Partition the keyspace into N independently-locked LRU shards, routing by
     hash(key) % N. A key is always guarded by the same lock (correctness kept),
     threads on different shards never contend (~N-fold less contention), and since
     no op ever holds two shard locks, deadlock is impossible.
- Q: Why is total size <= capacity guaranteed for the sharded cache?
  A: Total capacity is split across shards (sum of per-shard capacities), so the
     sum of per-shard sizes can't exceed it by construction. Tests assert BOTH the
     total and every per-shard size.
- Q: The unsynchronized-counter demo shows lost updates — why PRINT the result
     rather than assert a race occurred?
  A: Races are nondeterministic; a run may or may not lose an update. Asserting a
     race happened would flake. Print observed-vs-expected to illustrate WHY the
     lock is needed; assert only deterministic invariants.

## Day 78 — Thread Pool / Executor
- Q: Two hand-offs, two primitives — name each and why it fits.
  A: The task queue is many-writer/many-reader: a Condition makes "is there work OR
     are we shutting down?" one atomic decision and idle workers sleep (no
     busy-wait). Each Future is single-writer/many-reader: an Event gives a
     race-free one-shot publish that any number of result() callers block on.
- Q: How do poison pills make shutdown deterministic, and how does pill placement
     encode drain-vs-drop?
  A: One sentinel per worker guarantees every worker wakes and exits exactly once.
     Appending pills AFTER the backlog drains it first (wait=True); clearing the
     backlog before adding pills drops it (wait=False).
- Q: Why must a worker catch BaseException around a task, and what would happen
     otherwise?
  A: One bad task must never shrink the pool. Catch the exception, stash it in the
     Future, and loop. Otherwise a raising task kills its worker and the pool
     silently loses capacity.
- Q: What invariants prove correctness, and why not assert on the schedule?
  A: A lock-guarded run counter proves "every task ran exactly once"; is_alive()
     over workers proves "clean shutdown, no leaks". Both hold under any
     interleaving; never sleep for correctness or assert a race happened.

## Day 79 — Bounded Connection Pool
- Q: Why guard (idle list, in_use count, created count) with a SINGLE Condition?
  A: So "available + in_use == total AND in_use <= size" is never observably
     broken — the accounting moves as one atomic unit. Splitting them across locks
     is exactly how pools over-issue connections.
- Q: How does acquire() block without spinning, and how does the timeout deadline
     survive spurious wakeups?
  A: `while nothing free: cond.wait(remaining)`; release() calls cond.notify(). The
     predicate loop survives spurious/lost wakeups, and a shrinking `remaining`
     recomputed each pass implements the deadline correctly across multiple wakeups.
- Q: Why must lease() release in a `finally`, and what's the classic bug it fixes?
  A: The context manager returns the connection on the normal path AND on
     exception. A leaked lease on an error path is the single most common
     hand-rolled-pool bug — the next acquire would block forever.
- Q: When and where is a broken connection replaced, and why there?
  A: On acquire, UNDER the lock: discard the dead one, build a replacement via the
     factory, and fix the accounting before releasing — so a caller never receives
     a dead connection and the cap still holds.

## Day 80 — Deadlock-Free Money Transfer / Bank
- Q: Describe the deadlock a naive transfer causes and which Coffman condition it
     hits.
  A: transfer(A,B) grabs A then B while transfer(B,A) grabs B then A; each holds
     what the other needs — CIRCULAR WAIT. Locking in ARGUMENT order is the bug.
- Q: What's the fix, and why does it make deadlock impossible?
  A: GLOBAL LOCK ORDERING (resource ordering): impose a total order on locks
     (account id) and always acquire in that order regardless of src/dst. A
     wait-for cycle then can't form — denying the 4th Coffman condition.
- Q: Why put the ordering rule in ONE `_locked` context manager, and why per-account
     locks rather than one global bank lock?
  A: Centralizing it means no call site can lock in argument order and reintroduce
     the cycle (plus RAII release-in-reverse). Fine-grained per-account locks let
     transfers on disjoint pairs run in parallel; a global lock serializes everything.
- Q: How do you get an atomic multi-account transfer or a consistent total()
     without new deadlock risk?
  A: Hold ALL involved account locks for the whole operation, acquired in sorted id
     order (same rule, more locks). total() locks every account so no transfer is
     caught mid-flight between its debit and credit.

## Day 81 — Read-Write Lock + Thread-Safe Config Registry
- Q: What state does a ReadWriteLock track, and on what primitive?
  A: Three counters guarded by one Condition: active reader count, a writer-active
     flag, and a waiting-writer count. Every wait is a while-loop over its
     predicate, and every state change calls notify_all so readers AND writers
     re-check.
- Q: What is WRITER PREFERENCE, how is it implemented, and what does it prevent?
  A: Once a writer is WAITING, new readers block and queue behind it (acquire_read
     waits while writer active OR writers_waiting > 0). It prevents WRITER
     STARVATION — a nonstop reader stream can no longer defer a writer forever. The
     trade is slightly lower read throughput when writers are queued.
- Q: Why can a snapshot() never return a torn (half-applied) multi-key update?
  A: snapshot() copies the whole map under the READ lock, and update() applies the
     batch under the WRITE lock (exclusive). Mutual exclusion means a reader sees
     the map either entirely before or entirely after the write — never mid-apply.
- Q: Why can this RW-lock never deadlock, and how is it tested?
  A: It uses exactly ONE internal lock (inside the Condition), so there's no
     lock-ordering cycle possible; threads only block on the Condition and are
     always eventually notified. Tested by final invariants + a live monitor that
     checks mutual exclusion was never violated.

## Day 86 — Parallel DAG Task Executor
- Q: The scheduling decision spans several shared fields — why one Condition over
     all of them?
  A: "Can I start a task?" = a task is ready AND _running < N AND not done. Reading
     those under one lock makes the decision atomic; per-field locks would
     reintroduce check-then-act races (see ready, then the cap changes underneath).
- Q: What is the critical section on a task completion, and what race does it close?
  A: Decrement each successor's indegree and enqueue any that hit 0, all under one
     lock. Otherwise two deps finishing at once could both read indegree==1 and
     NEITHER enqueue the successor — a lost-wakeup that strands the task forever.
- Q: Why notify_all (not notify), and why run the task OUTSIDE the lock?
  A: A completion may make several successors ready and may need to wake workers to
     EXIT once _remaining hits 0; notify one could strand others. The task runs
     without the lock so peers dispatch in parallel — running user code under the
     lock would serialize the pool and defeat the point.
- Q: How is failure handled, and why do it atomically at failure time?
  A: A failed (or skipped) task can never let its dependents' deps all succeed, so
     mark the entire transitive downstream cone SKIPPED under the same lock — no
     worker can grab a doomed task in the gap. In-flight tasks are NOT cancelled.

## Day 87 — Thread-Safe Rate Limiter
- Q: What is the one check-then-act bug every interviewer probes, and the fix?
  A: "See an available token, then consume it" must be a SINGLE atomic step under
     one lock hold. Split them and two threads both read tokens==1, both consume,
     and you admit 2 on the last token — over-admission. The lock IS the correctness
     argument.
- Q: Why per-key locks plus a registry lock, rather than one global lock?
  A: Independent keys proceed in parallel; a global lock would serialize the whole
     service. The registry lock is held only for the brief get-or-create so
     different keys never contend on it during allow().
- Q: Why must get-or-create be atomic?
  A: If two threads first-touch a new key and each builds a limiter, the key
     silently gets DOUBLE its limit. One registry lock around the dict
     get-or-create (or dict.setdefault) guarantees one limiter per key.
- Q: Why inject a clock, and what does a FIXED FakeClock make provable?
  A: Never call time.time() inside the limiter. With the clock frozen the bucket
     never refills mid-test, so EXACTLY `capacity` admits succeed regardless of
     thread interleaving — a deterministic count, no flaky sleeps. Advancing it
     refills by an exact, computable amount.

## Day 88 — Thread-Safe Store: Optimistic vs Pessimistic Concurrency Control
- Q: Why does an unsynchronized read-modify-write LOSE updates?
  A: Two threads read the same value, both add, both write — one overwrite clobbers
     the other. Demonstrate it with a FORCED interleave (events), never by hoping a
     race shows up.
- Q: Contrast the pessimistic and optimistic fixes for add(key, delta).
  A: PESSIMISTIC: one lock PER KEY held across the whole read-modify-write, so
     writers serialize — no wasted work. OPTIMISTIC: a version per key; read
     unlocked, compute, then an atomic compare-and-swap that installs only if the
     version is unchanged, else RETRY — no lock held while computing.
- Q: How do you choose between them?
  A: By contention. Hot key / high contention -> pessimistic (no retry storms).
     Mostly-uncontended, read-heavy, or you want no held locks -> optimistic CAS
     (retries are rare). Same call as the DB-layer version (dbms Day 16b).
- Q: In the optimistic path, why is the lock held ONLY for the compare-and-swap,
     and what does the retry loop guarantee?
  A: It models a single hardware CAS instruction — the read and compute run fully
     in parallel (unlocked); only the swap is atomic. A CAS that sees a bumped
     version fails, so the thread re-reads the fresh value and retries, converging
     to the exact final value (T*N) with no lost update.
