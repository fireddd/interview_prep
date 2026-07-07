# Recall — Week 4: Async & Futures

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week4_async_futures`.

## Day 24 — Cooperative Concurrency with C++20 Coroutines
- Q: What exactly makes a C++ function a coroutine, and where does its paused state live?
  A: Its body uses co_await, co_yield, or co_return (the suspension points). An
     ordinary function's locals die on return; a coroutine's must survive across
     suspends while the stack unwinds, so the compiler heap-allocates a coroutine
     FRAME holding params, locals, a resume pointer, and the promise object.

- Q: When you write `co_yield v` in a generator, which promise method runs and what does it do?
  A: promise_type::yield_value(v). It stashes v into the promise (current_value_)
     and returns an awaiter (suspend_always here), so the coroutine suspends and
     the consumer can pull the value. Reaching the end of the body calls
     return_void; a throw goes to unhandled_exception.

- Q: Why does a coroutine's own local state need no mutex between suspension points?
  A: Coroutines are COOPERATIVELY scheduled — control only leaves at an explicit
     co_await/co_yield, never preemptively mid-instruction. Between suspends the
     body runs to completion with no interleaving, so no data race on its locals.
     (The cost: if it never yields, nothing else on that thread runs.)

- Q: What are the three awaiter methods co_await calls, and what is "symmetric transfer"?
  A: await_ready (return true to skip suspension), await_suspend (park; may
     RETURN a coroutine_handle to resume directly), await_resume (produce the
     awaited value). Symmetric transfer = returning the child/continuation handle
     from await_suspend so control jumps straight there without growing the stack.

- Q: Who owns the coroutine frame and what happens if you forget it?
  A: You (the library author) own it via std::coroutine_handle; you must call
     handle.destroy() (typically in the wrapper's destructor). Forget and you leak
     the heap frame. Copies are deleted; move nulls the source handle.

## Day 25 — Deadlock Detection with a Wait-For Graph
- Q: Define a wait-for graph and state the exact condition for deadlock on it.
  A: One node per transaction; a directed edge T -> U means "T is blocked waiting
     for a lock currently held by U." Theorem: the system is deadlocked IFF the
     wait-for graph contains a directed cycle.

- Q: Why is a chain T1->T2->T3 (T3 waiting on nobody) NOT a deadlock, but a cycle is?
  A: The sink T3 waits on no one, so it can finish, release its locks, and unblock
     the chain — it drains. A cycle has no sink: every member waits on another
     member, so no one can ever proceed. Only a cycle is fatal.

- Q: How does the white/gray/black DFS both detect the cycle AND reconstruct it?
  A: Color a node gray when it enters the DFS stack, black when fully explored. A
     back edge u->v into a still-GRAY node closes a cycle (v is an ancestor of u on
     the stack). Walk parent pointers from u up to v to recover the actual cycle
     path for logging, not just a yes/no.

- Q: Contrast detection vs prevention by lock ordering, and which HFT prefers and why.
  A: Detection lets conflicts happen, runs the cycle check, and aborts/rolls back a
     victim — cost is an unbounded rollback. Prevention numbers every lock and
     requires acquiring in increasing order, so wait-for edges only climb and no
     cycle can form (scoped_lock's reason to exist). HFT prefers ordering because a
     rollback is a latency spike it can't afford; big DBs lean on detection.

## Day 26 — Lock-Free Concepts: Atomics, CAS, Progress Guarantees
- Q: State precisely what compare_exchange_weak returns and what it writes on failure.
  A: It atomically checks whether the atomic still equals `expected`; if so it
     stores `desired` and returns true. On failure it writes the CURRENT value back
     into `expected` and returns false — so a retry loop needs no separate reload.
     `weak` may ALSO fail spuriously (report failure though the compare matched).

- Q: Why is a CAS retry loop lock-free but not wait-free, and which thread starves?
  A: Whenever your CAS fails it's because some OTHER thread's CAS succeeded, so the
     SYSTEM always advances (lock-free). But an individual thread can lose the race
     arbitrarily many times, so it's not wait-free — that unlucky thread starves.
     fetch_add, one indivisible RMW, is wait-free by contrast.

- Q: Give one operation where fetch_add works and one that forces a CAS loop.
  A: fetch_add: a plain +1 counter — a read-modify-write the hardware does directly
     in one instruction. CAS loop: when the new value depends on the old in a way
     fetch_add can't express — "increment only if even", a running max, or swinging
     a pointer in a linked structure.

- Q: In a spinlock built from atomic_flag, why acquire on lock() and release on unlock()?
  A: test_and_set with ACQUIRE on lock makes everything the previous holder wrote
     before its RELEASE-clear on unlock visible to the new holder. Acquire+release
     form the happens-before edge that turns the critical section into a real
     barrier both ways. (A spinlock is still a blocking LOCK, not lock-free.)

## Day 27 — Futures, Promises, and shared_future
- Q: How does an exception thrown in a worker reach the thread that waits on the future?
  A: The producer calls promise.set_exception(std::current_exception()) — or with
     async/packaged_task just lets it escape the task — storing the exception in the
     shared state instead of a value. The consumer's future.get() RETHROWS it on
     the consumer thread, so you can try/catch around get() as if it ran locally.

- Q: What does wait_for return and how do you use it for a timeout?
  A: A std::future_status: ready, timeout, or deferred. It blocks at most the given
     duration. You poll with a deadline: if ready, take the result; if timeout,
     proceed with a fallback instead of blocking forever — essential for latency
     budgets. wait() (no consume) and get() (waits AND moves the value out) differ.

- Q: Why is std::future single-get and move-only, but shared_future copyable and repeatable?
  A: future.get() MOVES the value out of the shared state, so a second get is UB —
     it's a one-time handle. shared_future is the fan-out sibling: copy one to each
     of N waiters; they only READ the once-published state, so every copy can call
     get() repeatedly and all see the same value with no race.

## Day 28 — Async Structural Patterns (Pipeline, Fan-out/Fan-in, Backpressure)
- Q: Why does a bounded blocking queue need TWO condition variables, not one?
  A: There are two distinct wait reasons: a pusher waits on not_full_ while full, a
     popper waits on not_empty_ while empty. Two CVs wake exactly the side that can
     now progress. One CV would wake pushers to recheck "empty" and poppers to
     recheck "full" — spurious wakeups and wasted cycles.

- Q: What is backpressure and how does the bound provide it structurally?
  A: A slow consumer forces a fast producer to slow down: push() blocks on a full
     queue, so the producer can't enqueue item N+1 until the consumer takes item N.
     This caps in-flight work (proven by the high-water mark <= capacity) regardless
     of timing — bounding memory and tail latency instead of an unbounded pile-up.

- Q: How do you shut a multi-stage pipeline down cleanly with no leaked or hung threads?
  A: A close() operation (the clean poison-pill): notify_all wakes every blocked
     thread; a popper that finds the queue closed AND drained gets nullopt and exits
     its loop. Shutdown cascades: stage1 closes q1, stage2 drains q1 then closes q2,
     etc., and every thread joins.

## Day 29 — Testing and Debugging Concurrent Code
- Q: State the exact C++ definition of a data race and why you can't just test it away.
  A: Two accesses to the same memory location, from different threads, not ordered
     by any synchronization, at least one a write. It's undefined behavior. You
     can't test it away because the failing interleaving may be astronomically rare
     — the number of interleavings is the multinomial (n*k)!/(k!)^n, unenumerable.

- Q: How does ThreadSanitizer find a race it did not actually trigger this run?
  A: TSan instruments every memory access and builds the happens-before graph AS
     the program runs. When it sees two conflicting accesses (one a write) with no
     happens-before edge between them, it reports the race with both stacks — even
     if that interleaving didn't corrupt anything on this particular run.

- Q: Why pin the RNG seed in a concurrency stress test?
  A: Seeding with a constant makes the WORKLOAD (random sizes/keys) identical every
     run, so the expected result is a known constant and any failure is
     reproducible. You remove nondeterminism from the data, leaving the interleaving
     (what you're actually testing) as the only variable — while the stress loop
     samples thousands of interleavings.

## Day 30 — Week Capstone: Building a Real Thread Pool
- Q: Why wrap the callable in a packaged_task instead of a raw std::function?
  A: packaged_task binds the callable to a promise: invoking it auto-fulfills the
     associated future with the return value OR any thrown exception. That's how
     submit() hands back a future the caller can gather. (It's move-only, so it's
     held via shared_ptr to fit inside the copyable std::function queue entry.)

- Q: Walk through graceful shutdown that loses no task and leaves no thread unjoined.
  A: Set stopping_ under the lock, notify_all on both CVs. Each worker's predicate
     is "stopping_ OR queue non-empty"; it keeps DRAINING and running tasks and only
     returns once stopping_ AND the queue is empty. Then join every worker — never
     detach. shutdown() is idempotent; the destructor calls it too.

- Q: Where is the happens-before edge that makes the gathering thread see a task's result?
  A: future.get() synchronizes-with the task's completion inside the pool. So when
     the aggregator calls get(), it sees everything the task wrote before it
     finished (relaxed increments inside are fine — get() provides the ordering).

## Day 31 — std::async and Launch Policies
- Q: Difference between launch::async and launch::deferred, and the deferred trap?
  A: launch::async runs the task on a NEW thread starting now. launch::deferred does
     NOT run it until the first get()/wait(), and then runs it LAZILY on the CALLING
     thread — not concurrency, a delayed synchronous call. If you never touch the
     future, a deferred task NEVER RUNS.

- Q: Why can `std::async(std::launch::async, work);` on a line by itself run sequentially?
  A: The future returned by an async-policy async has a BLOCKING destructor that
     joins the task. A bare statement makes that future a temporary destroyed at the
     semicolon, so each task is joined immediately — the loop serializes. Fix: STORE
     the futures in a vector and let them destruct only after all are launched.

- Q: Why is the default std::async(f) a hazard, and how do you detect a deferred future safely?
  A: The default policy is async|deferred — the implementation may pick either, so
     "same" code runs parallel on one machine and sequential on another. Detect
     deferred WITHOUT running its side effects via future.wait_for(0s) ==
     future_status::deferred. Always pass an explicit policy in real code.

## Day 32 — Packaged Tasks and gather / when_all
- Q: What does packaged_task give you that a bare lambda + thread does not?
  A: Separation of the result-mailbox from execution: you call get_future() to hold
     the future HERE, then hand the task to a different thread/pool to run there, and
     collect the result later. Invoking task(args) stores the return value OR
     exception into that future automatically. It's move-only.

- Q: You fan out 100 tasks that finish in unpredictable order — how does gather return input order?
  A: gather(vector<future<T>>) indexes by POSITION: result[i] = futures[i].get(),
     walking the vector in order. get() blocks until that specific future is ready,
     so ordering is by input slot, not by finish time. After the loop every result
     is present and correctly placed.

- Q: One task in your gather throws — what does the caller observe, and why?
  A: The exception was stored in that future and is re-thrown the moment gather
     calls futures[i].get(); gather propagates it out of the loop. The caller gets
     all-or-throw: either every result or the first failing task's exception, never
     a half-filled vector with silent gaps.

## Day 33 — Coordination Primitives: latch, barrier, counting_semaphore
- Q: Latch vs barrier — which is reusable, and what resets it?
  A: A std::latch is a SINGLE-USE down-counter: count_down() to zero, then it stays
     open forever (cannot reset). A std::barrier is REUSABLE for phased work:
     arrive_and_wait() blocks all participants until the last arrives, runs the
     optional completion function once, then AUTOMATICALLY resets for the next round.

- Q: How does a counting_semaphore differ from a mutex?
  A: A semaphore has NO owner — any thread may release(), and the permit count can
     exceed one. It models "at most P threads inside this region" or "signal
     availability" (producer release(), consumer acquire()). A mutex is owned by the
     locker and is strictly 0/1 with lock/unlock by the same thread.

- Q: The barrier's completion function runs where and when, and what's the rule on it?
  A: Once per phase, on whichever thread arrives LAST, at the instant the phase
     completes and BEFORE anyone is released — so all other participants are blocked,
     making it safe to publish/reset shared state without a lock. It must not throw
     and should be cheap, because everyone is waiting on it.

- Q: When is a latch the right tool over collecting N futures?
  A: When you only need "all N are done" — no per-task result, no exception
     propagation. A latch is a single atomic counter, far cheaper than N shared-state
     futures. Use futures when you need the results or exceptions; a barrier when the
     same group syncs repeatedly. Pick the lightest primitive that fits.

## Day 34 — Async Composition: Continuations, Timeouts, Cancellation
- Q: std::future has no .then() — how do you build a continuation, and what type does it return?
  A: then(pool, fut, f): schedule a task on a thread pool that blocks on fut.get(),
     calls f on the value, and stores f's result into a new promise — returning a
     future<U> for the chained result. Chaining these makes load->transform->reduce
     flow as data through futures, each stage's output future feeding the next.

- Q: After wait_for returns timeout, is the future still valid and is the work still running?
  A: Yes and yes. The future stays valid and the background task keeps running (and
     keeps costing you). So proceed with a fallback instead of blocking — but you
     must still reap it (get) or cancel it, else ~future blocks on the running task
     anyway. Timeout stops YOU from waiting; it does not stop the worker.

- Q: Why can't you just kill a thread that's taking too long, and what do you do instead?
  A: There is no safe std::thread::kill: a thread murdered mid-op might hold a locked
     mutex (permanently locked), leave a half-updated structure (corrupt), or leak a
     resource. Cancellation must be COOPERATIVE — the worker polls
     token.stop_requested() at checkpoints and unwinds normally (destructors,
     unlocks, clean return). std::stop_source requests; std::stop_token observes.

## Day 35 — The Reactor Pattern: an Event Loop over Simulated Readiness
- Q: Describe the reactor's three parts — what does poll() return and what does run() do?
  A: An fd->handler table (register_handler fills it), a demultiplexer poll() that
     reports which fds are READY (real code: epoll_wait/kevent; here: drain an
     injected event queue), and a dispatcher run() that pulls each ready event and
     calls that fd's callback synchronously until drained. One thread, many
     connections.

- Q: Reactor vs proactor — what does each signal, who does the I/O, and who owns the buffer?
  A: A REACTOR signals READINESS ("fd is readable now, YOU do the read"): the app
     reads synchronously in the callback and supplies the buffer at read time — maps
     to epoll/kqueue. A PROACTOR signals COMPLETION ("the read is DONE, here's the
     filled buffer"): the system did the I/O into a buffer you supplied up front —
     maps to IOCP/io_uring. Buffer ownership/timing is the tell.

- Q: What happens if a callback blocks in a single-threaded reactor, and what's the fix?
  A: The loop is single-threaded, so a handler that sleeps, does a synchronous DB
     call, or runs a long CPU loop freezes EVERY other connection until it returns —
     the whole server goes unresponsive. Rule: keep callbacks tiny and non-blocking;
     offload slow work to a thread pool or split it into more non-blocking steps.
