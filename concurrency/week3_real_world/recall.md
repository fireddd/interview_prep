# Recall — Concurrency Week 3: Real-World Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week3_real_world`.

## Day 19 — Thread Pool — Building One from Scratch
- Q: What two components ARE a thread pool, and what problem does reusing threads solve?
  A: A work queue + a fixed set of reusable worker threads. Thread creation is
     expensive; a pool amortizes it by having workers loop pulling tasks off the
     queue instead of spawning a thread per task.
- Q: In `as_completed()` vs `map()`, what's the ordering difference and when do you want each?
  A: map() yields results in SUBMISSION order (blocks on the next one).
     as_completed() yields futures in COMPLETION order — use it to process fast
     results immediately instead of waiting on a slow earlier task.
- Q: Pool sizing: I/O-bound vs CPU-bound — what's the rule and why?
  A: I/O-bound -> more threads than cores (they mostly wait; the GIL is released
     during I/O). CPU-bound -> threads don't help (GIL serializes); use a
     ProcessPoolExecutor. Always benchmark your actual workload.
- Q: How does the scratch pool shut down cleanly, and what's the stdlib equivalent?
  A: Enqueue one poison pill per worker so each exits its loop; join the
     threads. In concurrent.futures that's shutdown(wait=True), which the
     context-manager form calls for you.

## Day 20 — Blocking Queue (LeetCode 1188)
- Q: What are the internal parts of a bounded blocking queue, and how do put/get use them?
  A: A deque + a mutex + two condition variables, not_full and not_empty. put()
     takes the mutex, waits on not_full if at capacity, inserts, signals
     not_empty. get() takes the mutex, waits on not_empty if empty, removes,
     signals not_full.
- Q: What does `maxsize` give you beyond bounding memory?
  A: Back-pressure. A bounded queue makes a fast producer BLOCK on put() when
     full, coupling its rate to the consumers' and preventing unbounded memory
     growth.
- Q: How does queue.join() know all work is done — the exact mechanism?
  A: An internal "unfinished tasks" counter: each put() increments it, each
     task_done() decrements it. join() blocks (on a condition variable) until the
     counter reaches zero. Missing a task_done() means join() hangs forever.
- Q: block=False vs timeout on get()/put() — what does each do on an unavailable queue?
  A: block=False raises immediately (queue.Empty / queue.Full). timeout=N blocks
     up to N seconds then raises. Both let you avoid waiting forever on a stuck
     peer.

## Day 21 — Rate Limiter
- Q: Token bucket vs sliding window — what's the behavioral difference callers feel?
  A: Token bucket allows BURSTS up to capacity, then throttles to the refill
     rate. Sliding window enforces a strict count in any rolling interval — no
     bursting. Bucket is more flexible; window is simpler and stricter.
- Q: Why does the "check tokens, then consume" step need a lock, and what's the bug without it?
  A: It's a TOCTOU race: two threads both read 1 token available, both decide
     they may proceed, both consume — spending the same token twice and
     exceeding the limit. The check+update must be atomic under one lock.
- Q: What is "lazy refill" in the token bucket and why prefer it to a background thread?
  A: On each request you compute tokens to add from elapsed time
     (elapsed * rate, capped at capacity) instead of a timer thread topping up.
     No extra thread, no scheduling overhead — refill is driven by usage.
- Q: How do you rate-limit per client without one giant lock, and why does single-process limiting fail at scale?
  A: A registry of independent limiters, each with its own lock, so clients
     don't contend with each other. Across multiple server processes, in-memory
     counters diverge — use a shared store (Redis) so limits are global.

## Day 22 — Thread-Safe Singleton
- Q: What is the exact race in the naive lazy singleton?
  A: Two threads both evaluate `if _instance is None` as True before either
     assigns, so both construct an object and you end up with two "singletons"
     — one silently overwrites the other.
- Q: A plain lock around get_instance fixes it — so why is double-checked locking better?
  A: The plain lock forces EVERY call to acquire, even after the instance exists
     (pure overhead on the hot path). DCL checks without the lock first, returns
     immediately if built, and only the first racing callers take the lock and
     re-check inside it.
- Q: Walk the double-checked locking sequence.
  A: (1) check `_instance is None` without the lock; if set, return it. (2) else
     acquire the lock. (3) re-check inside the lock (another thread may have
     built it while you waited). (4) construct only if still None, then release.
- Q: Why is a metaclass the preferred singleton in new Python code?
  A: The metaclass intercepts __call__ and runs DCL there, so any class using it
     becomes a singleton with zero boilerplate and is hard to misuse — and each
     class gets its own independent instance.

## Day 23 — Thread-Safe LRU Cache
- Q: Why is OrderedDict the right backing structure for LRU?
  A: It gives O(1) move_to_end (mark a key most-recently-used on access) and
     O(1) popitem(last=False) (evict the least-recently-used) — both operations
     LRU needs on every hit and eviction.
- Q: What breaks if get/put aren't locked, given each dict op is "atomic"?
  A: The LRU logic is multi-step: get = lookup + move_to_end; put on a full
     cache = insert + popitem. Interleaving those steps corrupts the ordering /
     size invariants even though individual dict ops don't crash.
- Q: A single lock makes it correct but caps throughput — what are the scaling options for read-heavy use?
  A: A ReadWriteLock (overlap reads) or sharding the cache into N independently
     locked segments keyed by hash, so concurrent operations on different shards
     don't contend.
- Q: What's the trick used to make corruption DETECTABLE in stress tests?
  A: Encode the key inside its stored value; a reader can then assert
     value-matches-key. If locking is broken and state tears, the mismatch is
     caught instead of silently passing.

## Day 24 — Multithreaded Web Crawler (LeetCode 1242)
- Q: Why must the visited-set check-and-add be a single atomic operation?
  A: Otherwise two threads both find a URL absent, both add it, and both fetch
     it — duplicate work. Wrapping "if url not in visited: visited.add(url)" in
     one lock makes the decision exclusive.
- Q: How does the crawler know it's DONE, given workers keep pulling from a shared queue?
  A: queue.join() blocks until every put() has a matching task_done(), i.e. the
     unfinished-tasks counter hits zero. Then the main thread signals workers to
     exit (e.g. via an Event or poison pills).
- Q: Why deduplicate BEFORE enqueueing rather than when dequeuing?
  A: It keeps the queue small and avoids scheduling redundant fetches. The lock
     around visited makes the pre-enqueue check safe; dedup-on-dequeue would let
     duplicates pile up and waste queue space and fetches.
- Q: How do you bound crawl depth in a queue-based BFS?
  A: Attach metadata (the depth) to each queue item. A worker only enqueues a
     page's links if current depth < limit, so it stops following once the
     boundary is reached.

## Day 25 — Thread-Safe Logger
- Q: Is Python's stdlib logging thread-safe, and what does that mean for custom loggers?
  A: Yes — stdlib logging handlers lock internally, so concurrent log calls are
     safe. A hand-rolled logger has no such protection; you must put an explicit
     Lock around any shared state (buffer, file handle).
- Q: How does buffered logging improve throughput, and what must you add for correctness on shutdown?
  A: Batching records amortizes the per-write I/O cost. You need a background
     flusher thread plus a stop Event so the buffer is drained on clean shutdown
     — otherwise buffered records are lost when the program exits.
- Q: How does threading.local() help a logger, and what does it avoid?
  A: It gives each thread its own context (e.g. request id) carried into log
     messages, so per-thread context doesn't leak into other threads' output and
     you don't need locks to keep contexts separate.

## Day 26 — Thread-Local Storage and Context Variables
- Q: What does threading.local() give you, and why does it need no locks?
  A: Each thread gets its own private attribute namespace on the object, so
     there's no shared state to race on — no cross-thread leakage, no locking.
     Common uses: per-thread DB connections, request context, recursion guards.
- Q: Why does threading.local() BREAK under asyncio?
  A: Many coroutines run on ONE thread, so they all share that thread's local
     namespace. Context meant for one task bleeds into others — thread identity
     no longer maps to logical task.
- Q: What replaces threading.local() for async correctness, and what's the guarantee?
  A: contextvars.ContextVar. Each asyncio Task gets its own copy of the context
     automatically, so a value set in one task is isolated from concurrently
     running tasks.
- Q: How do you propagate a ContextVar's context INTO a thread-pool worker?
  A: copy_context() snapshots all ContextVars; hand that snapshot to the worker
     and run the function via Context.run(), which executes it inside the copied
     context so the worker sees the caller's values (e.g. request id).
