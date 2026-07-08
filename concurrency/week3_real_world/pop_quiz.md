# Pop Quiz — Python Concurrency, Week 3: Real-World

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a component's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech thread_pool`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Thread Pool — `day_19_thread_pool.py`
1. Why use a thread pool instead of spawning a thread per task? Name the three problems it solves.
2. What are the two structural parts of a thread pool's architecture?
3. What is a Future, and how does it decouple submit from execution?
4. How does a worker thread's loop work, and how do you shut it down cleanly?
5. `submit()` vs `map()` — what does each return, and what ordering does `map()` guarantee?
6. What does `as_completed()` give you that `map()` doesn't?
7. How do you size a pool for I/O-bound vs CPU-bound work, and what's Python's default?
8. Why do thread pools give NO speedup for CPU-bound work in CPython, and what do you use instead?

## Blocking Queue — `day_20_blocking_queue.py`
1. What are `queue.Queue`'s internals — what lock and condition variables back it?
2. Describe `put()` and `get()` blocking behavior, including `block=False` and `timeout`.
3. What does `maxsize` do, and what property does a bounded queue provide?
4. How do `task_done()` and `join()` work together? What counter drives them?
5. Interviewer: "Design a bounded blocking queue." Give the primitives and the put/get logic.
6. When would you reach for `PriorityQueue` vs `LifoQueue`?
7. In the custom `BlockingQueue`, why can `not_full` and `not_empty` share one underlying lock?

## Rate Limiter — `day_21_rate_limiter.py`
1. Describe the token bucket algorithm: what refills, at what rate, and what does a request cost?
2. What does "lazy refill" mean, and why is it better than a background thread?
3. Describe the sliding window algorithm and its memory trade-off.
4. Token bucket vs sliding window — the trade-off, and when you'd pick each?
5. What is the TOCTOU race in a rate limiter, and how do you prevent it?
6. What does token bucket allow that sliding window forbids?
7. How does per-client rate limiting work, and how do you keep clients from contending?
8. Why do these in-process limiters fail across multiple server processes, and what's the fix?

## Thread-Safe Singleton — `day_22_thread_safe_singleton.py`
1. What does a singleton guarantee, and how does the naive check-then-create break under concurrency?
2. What's the fix with a plain Lock, and what's its cost?
3. Explain double-checked locking (DCL): the two checks and why each exists.
4. Why is the outer (lock-free) check safe in CPython specifically?
5. How does the metaclass approach make a class a singleton, and what does it intercept?
6. Which approach is preferred for new code and why?
7. Interviewer: "What is double-checked locking and why does it work in Python?"

## Thread-Safe LRU Cache — `day_23_thread_safe_lru_cache.py`
1. What is the LRU eviction policy, and which data structure backs it in Python?
2. Which two `OrderedDict` operations give O(1) LRU, and what does each do?
3. What are the time complexities of `get` and `put`, and why?
4. What corrupts without a lock, and what's the fix?
5. On a `get`, what must you do besides return the value? On a `put` at capacity?
6. What's the downside of a single lock for a read-heavy workload, and two ways to improve it?
7. In the stress test, how do you detect data corruption programmatically?

## Multithreaded Web Crawler — `day_24_multithreaded_web_crawler.py`
1. How do you model the web, and what traversal does the crawler perform?
2. Interviewer: "Design a multithreaded web crawler." Name the two shared structures and the worker loop.
3. What is the TOCTOU race on the visited set, and how do you make check-and-add atomic?
4. Why deduplicate BEFORE enqueueing rather than after dequeueing?
5. How do you detect that all crawling is finished and shut the workers down?
6. How do you implement a depth limit, and what do you attach to each queue item?
7. Why is `queue.Queue` the right frontier, and what do `task_done()`/`join()` buy you?

## Thread-Safe Logger — `day_25_thread_safe_logger.py`
1. Is Python's stdlib `logging` module thread-safe? How does it achieve that?
2. When would you build a custom logger, and what's the one rule you must follow?
3. What is buffered logging, why do it, and what makes the buffer dangerous?
4. How does a buffered logger flush, and how do you shut it down cleanly?
5. What does `threading.local()` give a logger, and a concrete use for it?
6. Interviewer: "Why use buffered logging?"

## Thread-Local Storage & Context Variables — `day_26_thread_local_contextvars.py`
1. What is `threading.local()`, and how does it work internally (no locks needed — why)?
2. Name three real-world uses of thread-local storage.
3. Why does `threading.local()` break in asyncio code?
4. What does `contextvars.ContextVar` fix, and how does it interact with `asyncio.Task`?
5. What are the four core ContextVar operations, and what is a Token for?
6. What do `copy_context()` and `Context.run()` do, and what problem do they solve?
7. Give the request-ID-propagation pattern: how does an ID reach a log line without being passed as an argument?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Thread Pool
1. Creating a thread is expensive (OS allocates a 1-8 MB stack, sets up kernel structures, schedules it). A pool: (a) REUSEs a fixed set of workers across many tasks, (b) LIMITs concurrent threads to prevent resource exhaustion and context-switch thrash, (c) REDUCEs/amortizes creation overhead. Spawning 10,000 threads for 10,000 short tasks is wasteful.
2. A thread-safe work queue (callers submit callables) and a fixed set of worker threads that loop forever pulling tasks, executing them, and storing results.
3. A Future is a handle returned immediately from `submit()`, before the task runs. The caller can later call `future.result()` to block until the answer is ready. This decouples submitting (non-blocking) from executing (happens later on a worker).
4. Each worker loops: pull a task from the queue, execute it, store the result, repeat. To shut down cleanly, put one poison pill (sentinel, e.g. `None`) per worker; a worker that pulls `None` breaks its loop. `shutdown(wait=True)` sends pills and joins all workers.
5. `submit(fn, *args)` schedules one call and returns a Future immediately. `map(fn, iterable)` returns an iterator of results in the original SUBMISSION order (not completion order); internally it calls `submit()` per item.
6. `as_completed()` yields futures in the order they FINISH, letting you act on fast results immediately instead of waiting in submission order.
7. I/O-bound: more threads than cores (threads spend most time waiting on I/O); Python's default is `min(32, os.cpu_count() + 4)`. CPU-bound: one worker per core via a process pool. Too few threads leave I/O idle; too many add memory + context-switch overhead — measure your workload.
8. The GIL lets only one thread execute Python bytecode at a time, so CPU-bound threads can't run in parallel — extra threads just add overhead. Use `ProcessPoolExecutor` (separate processes, separate GILs) instead.

## Blocking Queue
1. A `collections.deque` wrapped by a mutex (Lock) and two Condition variables: `not_full` and `not_empty`. `put()` acquires the mutex, inserts or waits on `not_full`; `get()` acquires the mutex, removes or waits on `not_empty`. No external locks needed.
2. `put(item, block=True, timeout=None)` blocks until space is available; `block=False` raises `queue.Full` immediately; `timeout` caps the wait then raises `Full`. `get(block=True, timeout=None)` blocks until an item is available; `block=False` raises `queue.Empty`; `timeout` caps the wait then raises `Empty`.
3. `maxsize` caps the number of items (0 = unlimited). A bounded queue applies back-pressure: fast producers block on `put()` and slow down, preventing unbounded memory growth.
4. An internal "unfinished tasks" counter: each `put()` increments it, each `task_done()` decrements it. `join()` blocks (on a Condition) until the counter reaches zero — i.e. every enqueued item has a matching `task_done()`.
5. A mutex plus two condition variables `not_full` and `not_empty`. `put()`: acquire mutex, wait on `not_full` if at capacity, insert, signal `not_empty`. `get()`: acquire mutex, wait on `not_empty` if empty, remove, signal `not_full`.
6. `PriorityQueue` when you need lowest-value-first retrieval (use `(priority, item)` tuples) — e.g. a task scheduler. `LifoQueue` when you need stack (last-in-first-out) semantics.
7. The two conditions guard the same shared state (the buffer), so they're constructed on one shared Lock. A thread waiting on `not_empty` and a thread signaling from `put()` must be mutually exclusive over the buffer; sharing the lock keeps all buffer mutations serialized while still letting each condition wake its own waiters.

## Rate Limiter
1. A bucket holds up to `capacity` tokens, refilled at `refill_rate` tokens/sec. Each request consumes one token; an empty bucket means reject. Long-run throughput equals `refill_rate`, but bursts up to `capacity` are allowed.
2. Instead of a background thread adding tokens on a timer, refill is computed on demand: on each request, add `elapsed_time × refill_rate` tokens (capped at capacity) since the last call. No extra thread, no wasted wakeups — O(1) per request.
3. Track timestamps of recent requests; on each request, prune timestamps older than `window_seconds`, then reject if the remaining count is >= `max_requests`. Strict per-window limit, but memory grows with request volume since you store individual timestamps.
4. Token bucket allows bursts up to capacity and is O(1) (just a counter + timestamp); sliding window enforces a hard per-interval limit with no bursting but stores per-request timestamps (memory grows with throughput). Pick token bucket when short bursts are OK; sliding window when you need strict per-interval guarantees.
5. TOCTOU: two threads both check "tokens available?" (true), then both consume the same token, over-admitting. Fix: wrap the check-and-consume (refill + decrement) in a `threading.Lock` so it's atomic.
6. Token bucket allows short bursts up to the bucket capacity; sliding window forbids bursting (hard count within any rolling window).
7. A registry (dict) of independent limiters keyed by client ID, each with its own quota. Acquire the registry lock only to look up/create a client's limiter, then release it before calling that limiter's own `acquire()` — so per-client work doesn't serialize across clients.
8. Each process has its own in-memory bucket/window, so N processes allow N× the intended rate. Fix: use a shared store like Redis so the limit is enforced across all server processes.

## Thread-Safe Singleton
1. A singleton guarantees exactly one instance of a class exists. Naive `if _instance is None: _instance = cls()` breaks because two threads can both see `_instance` as `None` before either assigns, and each creates a separate object.
2. Wrap `get_instance` in a Lock so only one thread checks-and-creates at a time. Cost: every call acquires the lock, even after the instance already exists (the common, hot path).
3. Outer check `if _instance is None` WITHOUT the lock (fast path — skips locking once created); if it's None, acquire the lock and check `is None` AGAIN before creating. The inner check handles the case where another thread created it while you waited for the lock.
4. In CPython the GIL makes the outer attribute read atomic — you can't observe a torn/half-written pointer — so reading `_instance` without a lock is safe. After it's set, all subsequent calls take the lock-free fast path.
5. A metaclass overrides `__call__`, so `MyClass()` routes through `SingletonMeta.__call__`, which does DCL on a `_instances` dict keyed by class and returns the stored instance. Any class using the metaclass becomes a singleton automatically — no `get_instance()` needed.
6. The metaclass approach: it's Pythonic, requires zero boilerplate at call sites (`DatabasePool()` just works), multiple classes share the metaclass independently, and it's hard to misuse.
7. The outer check reads the shared instance attribute without the lock; the inner check re-verifies under the lock before creating. In CPython the GIL makes the outer read atomic (no torn pointer), so the fast path is safe; once the instance is set every later call skips the lock entirely.

## Thread-Safe LRU Cache
1. A fixed-size key-value store that evicts the least-recently-used entry when full. Backed by `collections.OrderedDict`, which maintains insertion/access order via an internal doubly-linked list.
2. `move_to_end(key)` marks a key as most-recently-used in O(1); `popitem(last=False)` evicts the oldest (head) entry in O(1).
3. Both `get` and `put` are O(1). `get` does a dict lookup plus `move_to_end` (relinks one node in the linked list); `put` does a dict insert and, if over capacity, `popitem(last=False)` removes the head — all constant time.
4. Concurrent `get`/`put` corrupt `OrderedDict`'s internal linked list (torn relinks). Fix: wrap every public method in a single `threading.Lock` so only one thread reads or mutates the structure at a time.
5. On `get`: call `move_to_end(key)` to mark it most-recently-used before returning the value. On `put` at capacity: after inserting, call `popitem(last=False)` to evict the least-recently-used entry.
6. A single lock serializes all access, including concurrent reads, wasting read parallelism. Improve with a ReadWriteLock (concurrent reads, exclusive writes) or by sharding the cache into independently-locked partitions.
7. Encode the key inside the stored value (e.g. `value = thread_id * 10000 + key`); on read, decode the key back out and assert it matches the requested key. A mismatch means a torn write / corruption.

## Multithreaded Web Crawler
1. The web is a directed graph of pages linking to pages. The crawler does BFS from a seed URL, discovering links and visiting pages level by level.
2. A thread-safe `queue.Queue` as the BFS frontier and a Lock-protected `visited` set. Worker loop: pull a URL, fetch the page, extract links, and enqueue only unvisited ones; dedupe before enqueueing.
3. Two threads both check "is this URL in visited?" (both see no), then both add it and enqueue it, fetching it twice. Fix: hold the visited-set lock across BOTH the membership check AND the add (check-and-add in one critical section).
4. Deduping before enqueueing keeps the queue small and prevents redundant fetches — a URL discovered by many pages is enqueued at most once, rather than being enqueued repeatedly and filtered later after wasting queue space and fetch work.
5. `queue.join()` blocks until every enqueued item has a matching `task_done()`; once it returns, all work is finished, and you set an `Event` to signal workers to exit their loops (workers use `get(timeout=...)` so they can check the event).
6. Make each queue item a `(url, depth)` tuple. Workers enqueue discovered links at `depth + 1` and drop anything where `depth >= max_depth` (depth 0 = seed only, depth 1 = seed's direct links, etc.).
7. `queue.Queue` is already thread-safe, so multiple workers can push/pull without external locks. `task_done()`/`join()` give clean termination detection — `join()` releases exactly when all enqueued work has been marked done.

## Thread-Safe Logger
1. Yes. The `logging` module acquires a per-handler lock inside every `emit()` call, so concurrent logging calls are serialized per handler and never produce garbled/interleaved output.
2. When you need structured fields, custom sinks, or filtering beyond the stdlib. Rule: protect any shared mutable state (buffers, file handles, streams) with a Lock and acquire it before every write.
3. Collect messages in an in-memory list and flush them in a single batch when a count threshold is hit or a timer fires, instead of writing on every call. Why: disk writes have per-call system-call overhead; batching amortizes it. Danger: the buffer is shared mutable state, so it needs a Lock.
4. Flush when the buffer reaches `max_size` (inline, under the lock) OR periodically via a daemon "flusher" thread on a timer. `shutdown()` sets a stop event, joins the flusher, and does a final flush under the lock so nothing is lost.
5. `threading.local()` gives each thread its own namespace, so you attach context (e.g. a `request_id`) once and it appears in every log line from that thread automatically — without leaking into other threads.
6. Writing to disk on every log call is expensive due to system-call overhead. Buffered logging accumulates messages in memory and flushes in a batch when a count threshold is reached or a timer fires. The buffer is shared mutable state so it needs a Lock, and a daemon thread handles periodic flushes to bound worst-case latency.

## Thread-Local Storage & Context Variables
1. A namespace where each thread sees its own independent copy of every attribute. Internally it's a dict keyed by thread ID, so each thread reads/writes its own sub-dict — no sharing means no locking needed.
2. Per-thread database connections (avoid sharing a non-thread-safe handle), request context in sync web servers (Flask's `g`/`request` via a thread-local-backed LocalStack), recursion guards (`reprlib.recursive_repr`), and logging context.
3. In asyncio, many coroutines (Tasks) run on the SAME thread, so they all share one `threading.local()` namespace. One Task's write clobbers another's value — a classic bug when reusing sync patterns in async code.
4. `contextvars.ContextVar` gives per-Task (not per-thread) isolation: each `asyncio.Task` gets its own COPY of the context at creation time, so Task A and Task B see their own values without interfering — even sharing one thread.
5. `ContextVar(name, default=...)` declares it; `var.get()` reads; `var.set(value)` sets and returns a Token; `var.reset(token)` reverts to the value from before that `set()`. The Token enables clean rollback (LIFO restore).
6. `copy_context()` snapshots ALL current ContextVars into a `Context` object; `ctx.run(fn, *args)` executes `fn` inside that snapshot (any `set()`s are isolated to the copy). This propagates async context to thread-pool workers: capture the context before submitting, then run the work inside it.
7. Declare a module-level `ContextVar`; `set()` it once at the request edge. Add a `logging.Filter` that reads the ContextVar and stamps `record.request_id` on every log record. Helper functions deep in the call chain log normally and the ID appears automatically — no argument threading through every layer (this is how OpenTelemetry propagates trace/span context).
