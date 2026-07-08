# Pop Quiz — Python Concurrency, Week 4: Advanced

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech gil`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## The GIL (Global Interpreter Lock) — `day_27_gil_deep_dive.py`
1. What is the GIL at the C level, and what invariant does it enforce?
2. What is the fundamental reason the GIL exists?
3. Walk the GIL switch lifecycle — what makes a running thread give it up?
4. What is `sys.getswitchinterval()` (default value), and is tuning it a correctness lever?
5. Why does threading speed up I/O-bound Python but not CPU-bound Python?
6. Using bytecode, explain why `counter += 1` is not atomic.
7. Does the GIL make Python thread-safe? Justify.
8. What does PEP 703 change to remove the GIL while keeping single-threaded performance close?

## Multiprocessing — `day_28_multiprocessing.py`
1. How does a `Process` differ from a `Thread` across memory, GIL, and overhead?
2. When do you choose multiprocessing over threading, and what's the tradeoff?
3. Why must process-spawning code sit under `if __name__ == "__main__":`?
4. `Pool`: what do `map`, `starmap`, and `apply_async` each do?
5. `Value`/`Array` vs `Manager` — what does each provide and what's the cost difference?
6. `Queue` vs `Pipe` for IPC — when do you pick each?
7. fork vs spawn vs forkserver — tradeoffs and platform defaults?
8. Why do threads give ~no speedup for CPU-bound work while processes give near-linear?

## Threads vs Processes (Quantitative) — `day_29_threads_vs_processes.py`
1. Rough memory overhead per thread vs per process, and the ratio between them?
2. Thread context switch vs process context switch — cost and why the difference?
3. "1 process × 8 threads" vs "8 processes × 1 thread": which wins for CPU-bound, and which for I/O-bound, and why?
4. State Amdahl's Law. With 10% serial code and 8 workers, what's the max speedup?
5. The Brian Goetz formula for thread count — write it and apply it to a web scraper (200ms I/O, 10ms parse, 8 cores).
6. `os.cpu_count()` returns 8 on a 4-physical-core HT machine. How many workers for CPU-bound work, and why?
7. Green threads: what are they, and where do Python's threads/asyncio/gevent fall (1:1, N:1, M:N)?
8. What is work stealing, and do Python's Thread/Process pools use it?

## Python Internals (Memory & GC) — `day_30_python_internals.py`
1. What's the minimum per-object overhead, and why is a Python `int` 28 bytes?
2. Describe the list growth pattern — over-allocation %, and what makes append amortized O(1)?
3. Reference counting — when is an object freed, and why does `sys.getrefcount` read one high?
4. Why is a cyclic GC needed on top of refcounting, and what are the generational thresholds?
5. What problem does `gc.freeze()` before `fork()` solve?
6. Small-integer cache and string interning — the ranges, and what `a is b` returns?
7. Why do these CPython internals matter specifically for concurrency?

## Asyncio — `day_31_asyncio.py`
1. What is the event loop, and what happens on each tick?
2. Concurrency vs parallelism — is asyncio one, both, or neither?
3. What does calling an `async def` function return, and what does `await` do?
4. `asyncio.gather()` — what does it do, and what does `return_exceptions=True` change?
5. `asyncio.create_task()` — what's it for, and what's the danger of not awaiting the task?
6. What is `asyncio.Semaphore` used for?
7. Why must you never call `time.sleep()` inside a coroutine?
8. Why are no locks needed to protect shared state across coroutines?

## Deadlock Detection — `day_32_deadlock_detection.py`
1. What is a deadlock (the circular-dependency definition)?
2. In a wait-for graph, what are the nodes and edges, and what signals a deadlock?
3. How do you detect a cycle, what coloring do you use, and what's the complexity?
4. How does timeout-based detection work, and what are its pros/cons vs graph-based?
5. How does a runtime `DeadlockDetector` catch a deadlock before it forms?
6. Name the four deadlock-prevention strategies.
7. Prevention vs detection — which do you reach for first, and why keep the other?

## Lock-Free Concepts — `day_33_lock_free_concepts.py`
1. What is compare-and-swap (CAS), and what's its signature/semantics?
2. Lock-free vs wait-free vs lock-based — the guarantee each makes?
3. Which CPython operations are effectively atomic vs not, and why is that only an implementation detail?
4. `queue.SimpleQueue` vs `queue.Queue` — the differences, and why is SimpleQueue's `put()` faster?
5. What is the ABA problem, and how do you fix it?
6. Why is a CAS retry loop considered lock-free?

## concurrent.futures (Advanced) — `day_34_concurrent_futures_advanced.py`
1. `add_done_callback()` — which thread runs the callback, and what are the two gotchas?
2. What order does `as_completed()` yield futures, and what happens with a `timeout`?
3. `wait(fs, return_when=...)` — the three modes and when to use each?
4. Three ways to handle exceptions from futures, and the silent-failure trap?
5. `ProcessPoolExecutor` — how does it differ from `ThreadPoolExecutor`, and its caveats?
6. Explain the fork/join pattern, and the pool-exhaustion deadlock to avoid.

## Concurrency Patterns for System Design — `day_35_system_design_patterns.py`
1. Fan-out/fan-in — describe it, and what larger pattern is it the backbone of?
2. How do you build a concurrent pipeline with queues, and where does backpressure come from?
3. Circuit breaker — the three states and the transitions between them?
4. Scatter-gather — what does it do and what does it trade?
5. How do bounded queues provide back-pressure, and what do they prevent?
6. How do these patterns compose in a real system?

## Backpressure — `day_36_backpressure.py`
1. What is backpressure, and what goes wrong without it?
2. How does a bounded `queue.Queue(maxsize=N)` implement backpressure with no coordination logic?
3. Name the three dropping strategies and when each is used.
4. What is load shedding, and how does it differ from dropping — with what benefits?
5. What are the async backpressure primitives?
6. Give three examples of backpressure in real systems.

## The Actor Model — `day_37_actor_model.py`
1. What is an actor — the three defining properties?
2. Why does the actor model need no locks or mutexes?
3. Actors vs shared-state-with-locks — the core tradeoff?
4. When would you choose actors over shared state?
5. What's the simplest Python actor implementation?
6. Explain supervision / "let it crash," and one-for-one vs one-for-all.
7. In what sense is Python's `multiprocessing` already actor-like?

## Hybrid Concurrency Pipelines — `day_38_hybrid_concurrency.py`
1. Why go hybrid — map the "download → process → DB-write" stages to concurrency models.
2. What is `loop.run_in_executor()`, and why do you need it inside async code?
3. `asyncio.to_thread()` vs `run_in_executor()` — the difference and limitation?
4. How do pipeline stages connect and shut down cleanly?
5. How do you size each pool (download / CPU / DB)?
6. Why cap download concurrency, and with what primitive?

## Low-Latency Concurrency Patterns — `day_39_low_latency_patterns.py`
1. Why do HFT systems use huge pages — what's the TLB coverage math (4K vs 2M)?
2. What does CPU pinning buy you, and what's the cost of a thread migrating cores?
3. NUMA: local vs remote memory latency, and the allocation rule?
4. Spin lock vs blocking lock — cost of each and when to use which?
5. What is cache warming, and how do trading systems apply it pre-market?
6. What is a TLB shootdown, why does it hurt every core, and how do you avoid it?
7. Why disable C-states and P-states for low latency?
8. In HFT, why is p50 nearly useless, and name three common causes of tail latency.

## Testing Concurrent Code — `day_40_testing_debugging.py`
1. Why is a passing concurrent test not proof of correctness?
2. What is stress testing and why does it help expose races?
3. What does `faulthandler` do for a hung/deadlocked process?
4. What problem does `threading.excepthook` solve?
5. How do `Barrier`/`Event` enable deterministic interleaving tests?
6. What's the "defense in depth" combination of all four techniques?

## Profiling Concurrent Code — `day_41_profiling_tools.py`
1. `cProfile` with threads — what's the key caveat?
2. What does asyncio debug mode (`debug=True`) catch?
3. What is `tracemalloc` for?
4. Why is `py-spy` the go-to production profiler?
5. How do you detect false sharing, and what does perf c2c report (HITM)?
6. In lock-contention analysis, what three signals do you look for, and name strategies to reduce contention.

## Concurrency Model Selection (Review) — `day_42_capstone_review.py`
1. Walk the decision tree: I/O-bound with many connections → ? few connections → ? CPU-bound → ?
2. You must call a blocking C library — which model, and why not asyncio?
3. What is the single most common concurrency bug, and its fix?
4. Name four common anti-patterns and their fixes.
5. For CPU-bound work that needs shared mutable state, what do you use?
6. What are the first two items on the performance checklist?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The GIL (Global Interpreter Lock)
1. The GIL is a single boolean mutex inside the CPython interpreter (ceval_gil.h). Invariant: at
   any instant exactly ONE thread holds it and executes Python bytecodes; all others wait.
2. Reference counting. Every object has an `ob_refcnt` that's constantly incremented/decremented;
   two threads doing `Py_DECREF` concurrently could corrupt the count (double-free / leak). The
   GIL serializes bytecode so refcount ops are safe without per-object atomics.
3. A thread acquires the GIL and runs. After `switch_interval` (default 5 ms) another thread sets
   a `gil_drop_request` flag; the holder sees it, releases the GIL, and signals a condition
   variable so a waiter can acquire and run. The GIL is ALSO released voluntarily around blocking
   I/O (via Py_BEGIN_ALLOW_THREADS) without waiting for the interval.
4. Default 0.005 s (5 ms). It's NOT a correctness knob — smaller = more switches/overhead, larger
   = possible starvation, but neither fixes races. Use real locks for correctness.
5. CPython releases the GIL around C-level blocking calls (socket recv/send, file I/O,
   `time.sleep`, many C extensions), so other threads run while one waits — real I/O overlap.
   For CPU work no thread ever blocks, so the GIL serializes them onto one core: ~1x.
6. `counter += 1` compiles to multiple bytecodes: LOAD (read value), LOAD_CONST 1, BINARY_OP
   (add), STORE (write back). The GIL can switch between any two, so two threads can both LOAD the
   same value and both STORE, losing an update.
7. No. The GIL makes individual bytecodes atomic, but a compound statement (`x += 1`, check-then-
   act) is multiple bytecodes, so a switch mid-sequence corrupts state. You still need explicit
   locks for compound operations.
8. PEP 703 (free-threaded / 3.13t): biased reference counting (fast non-atomic path for the owning
   thread, deferred/atomic for others), per-object locks on mutable containers, immortal objects
   (small ints, True/False/None), mimalloc replacing pymalloc, and stop-the-world GC for cycles.

## Multiprocessing
1. Each `Process` gets its own OS process: own interpreter, own memory, own GIL → true multi-core
   parallelism, but no shared state by default (variables are copied), higher creation overhead,
   and communication needs explicit IPC (pickling). Threads share memory but share one GIL.
2. Use multiprocessing for CPU-bound work needing true parallelism across cores (bypasses the
   GIL). Tradeoff: slower process creation and IPC requires serialization (pickling) of args/
   results.
3. On spawn-based systems (Windows, macOS default) each child re-imports the module; without the
   `__main__` guard that re-import re-runs the spawn code, recursively spawning processes forever.
4. `map(func, iterable)` = blocking, ordered parallel map; `starmap` = same but unpacks tuples for
   multi-arg functions; `apply_async(func, args)` = non-blocking, returns an AsyncResult you
   `.get()` later. Pool handles chunking, load-balancing, and result collection.
5. `Value`/`Array` are shared-memory primitives (a counter or fixed-size buffer) with a built-in
   lock (`get_lock()`), living in memory mapped into all children — fast. `Manager` runs a server
   process holding real Python objects (dict, list, etc.); other processes use proxies that
   forward every access over IPC — flexible but much slower.
6. `Queue` is multi-producer/multi-consumer and safe for many processes; `Pipe` is a two-endpoint
   connection, faster for exactly two processes (no locking overhead). Both serialize data.
7. fork (Linux default): fast copy-on-write clone, but dangerous — copies locks/FDs/threads in bad
   states, can deadlock. spawn (Windows/macOS default): fresh interpreter, re-imports module —
   safe with threads/GUI/CUDA but slower and args must be picklable. forkserver (Linux): forks
   from a clean server process, avoiding the dirty-fork problem; args still picklable.
8. Threads share one GIL, so only one runs Python bytecode at a time → no CPU speedup. Each
   process has its own interpreter and GIL, so all cores run in parallel → near-linear (bounded by
   Amdahl's law and IPC).

## Threads vs Processes (Quantitative)
1. Thread: ~100 KB (stack + kernel struct; default stack ~512 KB but count ~100 KB working).
   Process: ~30–50 MB (interpreter + imports). Processes are ~300–500x more expensive; 100 workers
   ≈ 10 MB (threads) vs 3–5 GB (processes).
2. Thread switch ~1–10 μs (same address space, no TLB flush). Process switch ~10–100 μs because it
   flushes the TLB and cold-starts L1/L2 caches (different address space) — plus indirect cache-
   miss cost.
3. CPU-bound: 8 processes win — the GIL serializes 8 threads onto one core (~1x) while 8 processes
   use all 8 cores (~7–8x). I/O-bound: 1 process × 8 threads wins — the GIL releases during I/O so
   all threads progress (~8x) with far less memory (~800 KB vs ~240–400 MB) and no IPC.
4. `speedup = 1 / ((1 − P) + P/N)` where P is the parallelizable fraction. 10% serial (P=0.9),
   N=8: `1 / (0.1 + 0.9/8) ≈ 4.71x` — not 8x. The serial fraction is the ceiling (N=∞ → 10x).
5. `N_threads = N_cpu × U_cpu × (1 + W/C)` — W = wait time, C = compute time, U_cpu ≈ 0.8. Scraper:
   W/C = 200/10 = 20, so `8 × 0.8 × 21 ≈ 134` threads, then tune from measurements.
6. Use physical core count (4), not logical. HT siblings share the same ALU/FPU, L1/L2, and TLB,
   giving only ~0–30% benefit for CPU work — not 2x. (Logical count is a fine baseline for I/O.)
7. Green threads are user-space threads scheduled by a runtime, not the kernel — cheap to create/
   switch (~100 ns) but can't use multiple cores alone, and one blocking syscall blocks all.
   Python: `threading.Thread` = 1:1 (kernel/pthreads); asyncio = N:1 cooperative on one thread;
   gevent = green threads via libev/libuv. M:N (Go goroutines, Erlang) mixes both.
8. Work stealing: each worker has its own deque; an idle worker steals from the TAIL of a busy
   worker's deque (owner works the head) to minimize contention. Python's ThreadPool/ProcessPool
   do NOT use it — they share one queue; use `chunksize=1` / `imap_unordered` for variable tasks.

## Python Internals (Memory & GC)
1. Minimum ~16 bytes: `ob_refcnt` (8) + `ob_type` (8). A Python int is 28 bytes: refcnt(8) +
   type(8) + `ob_size`(8) + one 4-byte digit — because ints are arbitrary-precision and `ob_size`
   counts digits. (C long = 8 bytes.)
2. Lists over-allocate ~12.5%: `new_allocated = (newsize >> 3) + (6 if newsize>=9 else 3) +
   newsize`. Each resize copies all pointers to a new array, but the spare capacity spreads that
   cost across many appends → amortized O(1).
3. When an object's refcount hits 0 it's freed IMMEDIATELY (no GC lag) — `__del__` fires at once.
   `sys.getrefcount(obj)` reads one higher than expected because passing the object as the call
   argument adds a temporary reference.
4. Refcounting can't free reference cycles (two objects referencing each other stay at refcount 1).
   The generational cyclic GC handles those: gen0 (new, collected most often), gen1, gen2 (long-
   lived, rare). `gc.get_threshold()` → (700, 10, 10).
5. `gc.freeze()` moves all current objects into a permanent generation the GC never scans. Before
   `fork()`, that stops the GC from touching (writing) those pages, so copy-on-write pages stay
   shared instead of being copied — big memory savings (Instagram/Discord use it).
6. Small ints −5..256 are pre-created/cached; short identifier-like strings are interned. So
   `a is b` is True for `100`/`"hello"` (same cached object) but False for `1000` or
   `"hello world!"`. `sys.intern()` forces interning.
7. Because concurrency behavior falls out of them: refcounting + threads is exactly why the GIL
   exists; the cyclic GC's stop-the-world pauses cause p99 tail-latency spikes; pymalloc isn't
   thread-safe (relies on the GIL); and free-threaded Python swaps all of this (biased refcounting,
   mimalloc, per-object locks).

## Asyncio
1. The event loop is a single-threaded scheduler holding a queue of ready coroutines and watching
   for I/O (epoll/kqueue/IOCP). Each tick: run ready callbacks until they hit `await`, poll the OS
   for I/O readiness, then wake coroutines whose I/O or timer is ready.
2. Concurrency = managing many tasks that make progress by interleaving (asyncio, one thread).
   Parallelism = running simultaneously on multiple cores (multiprocessing). asyncio is concurrent
   but NOT parallel.
3. Calling `async def` returns a coroutine OBJECT, not a result. `await` suspends the current
   coroutine, returns control to the loop, and resumes when the awaited coroutine/task/future is
   done.
4. `gather(*coros)` schedules them concurrently and returns results in the SAME order. Default
   (`return_exceptions=False`) re-raises the first exception; `return_exceptions=True` returns
   exceptions inline as results so one failure doesn't lose the others.
5. `create_task(coro)` wraps a coroutine in a Task scheduled to run in the background while the
   caller does other work (it advances whenever the caller awaits). Danger: you must eventually
   await/cancel it — an un-awaited task can silently swallow its exception.
6. `Semaphore(N)` limits how many coroutines enter a section concurrently (`async with sem:`) —
   essential for rate-limiting API calls, DB connections, or any capacity-limited resource.
7. `time.sleep()` blocks the OS thread, which freezes the entire event loop (every other
   coroutine stalls). Use `await asyncio.sleep()`, which yields to the loop.
8. Everything runs on ONE thread and only switches at explicit `await` points, so no two
   coroutines touch shared state simultaneously — there are no data races to lock against.

## Deadlock Detection
1. Two or more threads each waiting for a resource held by another in the group, forming a circular
   dependency, so none can make progress.
2. Nodes = threads; a directed edge A→B means "A is waiting for a resource currently held by B." A
   deadlock exists if and only if the graph contains a CYCLE.
3. DFS with three-color marking: white (unvisited), gray (in-progress on the current path), black
   (done). Encountering a gray node via a back-edge means a cycle. Complexity O(V + E).
4. Try to acquire each lock with a timeout (`Lock.acquire(timeout=N)`); if it returns False,
   assume possible deadlock, back off, release held locks, retry. Pros: simple, portable, catches
   most real deadlocks. Cons: doesn't prove a cycle exists — can false-positive under slow paths.
5. It tracks lock ownership (on acquire) and what each thread is waiting for (before acquire).
   Before every blocking acquire it rebuilds the wait-for graph and runs cycle detection; if a
   cycle is found it refuses the acquire (returns False) so threads finish instead of hanging.
6. (1) Acquire locks in a consistent global order; (2) timeout-based acquisition with back-off;
   (3) a single coarse lock instead of many fine ones; (4) lock-free designs (queues, actors) that
   remove the possibility structurally.
7. Prevention first (lock ordering, try-lock) — it avoids deadlocks entirely. Keep detection
   (graph/timeout monitoring) as a runtime safety net for the ones that slip through. Production
   often combines both.

## Lock-Free Concepts
1. CAS atomically reads a location, and if it holds the expected value, writes a new value,
   returning success/failure: `CAS(addr, expected, desired) -> bool`. Hardware provides it as one
   instruction (x86 CMPXCHG, ARM LDREX/STREX).
2. Lock-free: at least ONE thread makes progress in finite steps even if others stall (a CAS retry
   loop). Wait-free: EVERY thread finishes in bounded steps (strictly stronger). Lock-based:
   neither — a suspended lock holder blocks everyone.
3. Atomic (single bytecode under the GIL): `x = value`, `L.append(item)`, `D[k] = v`,
   `deque.append`. Not atomic (multiple bytecodes): `i += 1`, slicing, any check-then-act. It's a
   CPython implementation detail (GIL) — NOT a language guarantee, so don't rely on it for
   correctness.
4. `SimpleQueue` is an unbounded FIFO (3.7+) with a reentrant `put()` (safe in signal handlers);
   it has no maxsize, no `task_done`/`join`, no put-side blocking. It's faster because `put()`
   skips lock acquisition and relies on GIL-atomic `deque.append` — only `get()` locks.
5. In a CAS loop a value goes A→B→A; CAS sees A and succeeds even though the underlying state
   changed (e.g., a node was freed and reallocated). Fix: attach a monotonic version tag so
   (A,1) ≠ (A,3).
6. Because a CAS failure means some OTHER thread's CAS succeeded — so the system as a whole always
   advances; no thread can block all others by stalling while holding a lock.

## concurrent.futures (Advanced)
1. The callback runs in the WORKER thread that completed the task (protect shared state with a
   lock). Gotchas: if the future is already done when you attach, it fires immediately in the
   CALLING thread; and exceptions inside a callback are silently swallowed (logged) — wrap in
   try/except.
2. `as_completed()` yields futures in the order they FINISH (not submit order); pair it with a
   `{future: metadata}` dict. With a `timeout`, it raises `TimeoutError` once the deadline passes,
   leaving slow futures unconsumed.
3. `FIRST_COMPLETED` returns as soon as any future finishes; `FIRST_EXCEPTION` returns when any
   raises (or all finish); `ALL_COMPLETED` returns only after every future finishes. It partitions
   into (done, not_done). Use it to react to the first result/failure without iterating all.
4. `future.result()` re-raises the worker's exception in the caller; `future.exception()` returns
   the exception object (or None) without raising; or use `wait(FIRST_EXCEPTION)` to fail fast.
   Trap: an exception you never read via result()/exception() vanishes silently.
5. Same API, but each worker is a separate OS process, bypassing the GIL for CPU-bound work.
   Caveats: args and return values must be picklable, process creation is heavier, and shared
   state needs multiprocessing primitives (not threading). Use threads for I/O.
6. Fork/join: recursively split a problem into sub-tasks (fork = submit), solve concurrently, then
   wait and merge (join = result()). Deadlock risk: if every pool thread blocks on `.result()` of
   tasks it submitted, the pool has no free worker to run them — fix by raising max_workers or
   bounding recursion depth.

## Concurrency Patterns for System Design
1. Split a job into N independent sub-tasks (fan-out), run them in parallel across a pool, then
   merge results (fan-in). It's the backbone of map-reduce and parallel scraping; the key decision
   is how to partition work and whether partial results combine associatively.
2. Chain stages via bounded thread-safe queues; each stage runs in its own thread, reads its input
   queue, transforms, and writes the next queue. Bounded queues give natural backpressure (a fast
   stage blocks on `put()` until the slow one catches up); sentinel values signal shutdown.
3. CLOSED (calls pass through). After `failure_threshold` failures it trips to OPEN (reject
   instantly). After a cooldown it moves to HALF_OPEN, letting one probe through; success →
   CLOSED, failure → OPEN. Prevents hammering a failing dependency / cascading failures.
4. Send the same request to multiple backends and take the fastest response (cancel/ignore the
   rest). Trades extra compute for lower tail latency.
5. `queue.Queue(maxsize=N)` blocks the producer's `put()` when full, automatically throttling a
   fast producer to the consumer's pace — no coordination logic needed. Prevents unbounded memory
   growth / OOM.
6. They compose: a pipeline stage may fan-out internally, a scatter-gather call may be wrapped in a
   circuit breaker, and every queue boundary is an opportunity for back-pressure.

## Backpressure
1. Backpressure is the mechanism by which a slow consumer signals a fast producer to slow down.
   Without it, work piles up in an unbounded queue and RSS climbs linearly until the OS OOM-kills
   the process — an infinite buffer is just deferred failure.
2. `queue.Queue(maxsize=N)` blocks the producer on `put()` once N items are queued; the slow
   consumer draining a slot is what unblocks the producer. The queue IS the backpressure — memory
   stays flat and throughput is paced by the slowest stage.
3. Tail drop (reject the newest item when full — `put_nowait` + catch `Full`); head drop (evict the
   oldest to make room, keeping data fresh); Random Early Detection (probabilistically drop as the
   fill ratio climbs past a threshold, spreading drops instead of a cliff-edge at capacity).
4. Load shedding rejects work at the ENTRY point (HTTP 503, exception) before it enters the system,
   rather than buffering then dropping. Benefits: caller gets an immediate signal, no memory wasted
   on doomed work, integrates with circuit breakers/health checks.
5. `asyncio.Queue(maxsize=N)` gives cooperative blocking (`await q.put()` suspends the coroutine,
   not the thread); `asyncio.Semaphore(N)` caps concurrent tasks — backpressure on resource
   consumption.
6. TCP flow control (receiver's advertised window bounds unacked bytes in flight); Kafka consumer
   lag (broker retains, consumer reads at its own pace); `asyncio.StreamWriter.drain()` (suspends
   until the OS write buffer flushes); Reactive Streams demand signal.

## The Actor Model
1. An actor (a) has PRIVATE state no one else can read/write, (b) communicates ONLY via
   asynchronous messages, and (c) processes messages ONE AT A TIME (no internal concurrency). On a
   message it can send messages, create actors, update its state, or set how to handle the next.
2. State is never shared — each actor's state is touched only inside its single-threaded message
   handler. It turns a spatial problem (many threads on shared memory) into a temporal one
   (messages arrive in sequence at each mailbox), so data races are structurally impossible.
3. Shared state: fast direct memory access but tight coupling and hard correctness (deadlocks,
   races, priority inversion). Actors: slower per-op (message serialization) and harder request-
   response, but loose coupling and correctness by structure, not discipline.
4. When you need fault isolation (one actor crashing doesn't corrupt others), when state is
   naturally partitioned (per-user session, per-device, per-order-book), or when you want to
   distribute across machines (messages work over the network). Use shared+locks for tight, low-
   latency coordination where message overhead is unacceptable.
5. A thread + a `queue.Queue` inbox: `send()` puts a message; the `run()` loop dequeues and
   dispatches to `handle()` one at a time; a `None` poison pill signals shutdown. The queue is
   thread-safe and state is single-threaded, so no locks anywhere.
6. "Let it crash": don't defensively guard every path — let actors fail and have a SUPERVISOR
   restart them to a clean state. One-for-one: restart only the crashed child (independent
   children). One-for-all: restart ALL children (they share state / depend on each other).
   Supervisors form a tree.
7. Each process has its own memory (private state), communicates via Queue/Pipe/Manager (messages),
   and shares no mutable state — that's the actor model at the OS level. The difference: actors are
   conceptual (can be threads/coroutines), processes are OS-level and bypass the GIL.

## Hybrid Concurrency Pipelines
1. Real workloads mix I/O and CPU, and no single model is optimal for all. Download = I/O-bound →
   asyncio (or threads); Process/parse = CPU-bound → ProcessPoolExecutor (bypasses GIL);
   DB write = blocking I/O → ThreadPoolExecutor (doesn't starve the event loop).
2. `loop.run_in_executor(executor, func, *args)` runs a BLOCKING function in a thread/process pool
   and returns an awaitable Future. You need it because calling a blocking function directly in a
   coroutine freezes the whole event loop — it's the bridge between async and sync worlds.
3. `asyncio.to_thread(func, *args)` (3.9+) is shorthand for `run_in_executor` with the default
   thread pool. It CANNOT use a ProcessPoolExecutor — for CPU work via processes you must use
   `run_in_executor` with an explicit process pool.
4. Bounded `asyncio.Queue`s bridge stages (overlap + backpressure), and each stage watches for a
   sentinel (`None`) on its input queue to stop. Multi-worker stages need ONE sentinel per worker.
   Stages run concurrently via `asyncio.gather`.
5. Download: no pool needed — asyncio handles many connections on one thread. CPU pool =
   `os.cpu_count()` workers. DB/thread pool = match the DB's max connection count / API limit.
   Bounded queues (e.g. maxsize = 2×workers) sit between them.
6. 500 simultaneous HTTP connections get you rate-limited or OOM. Cap concurrency with
   `asyncio.Semaphore(50)` around the download coroutine.

## Low-Latency Concurrency Patterns
1. To cut TLB misses. A ~64-entry L1 TLB covers 64 × 4 KiB = 256 KiB with 4K pages, but 64 × 2 MiB
   = 128 MiB with 2M pages — a 512x jump. A TLB miss triggers a 4-level page-table walk (~10–100
   ns), so huge pages make misses essentially vanish for hot-path data.
2. Pinning (`os.sched_setaffinity`) keeps a thread on one core so its L1/L2 cache and TLB stay
   warm. A migration means cold caches + TLB flush → a ~5–10 μs latency spike. Combine with
   `isolcpus=` and IRQ affinity to fully dedicate a core.
3. Local memory ~80 ns, remote (across the QPI/UPI interconnect) ~140 ns — ~1.7x slower. Rule:
   allocate memory on the same NUMA node as the thread that uses it (numactl --membind).
4. Blocking lock: thread sleeps (context switch to kernel and back) — ~1–10 μs; good for long
   critical sections / oversubscribed systems. Spin lock: busy-waits, no syscall — ~10–100 ns
   uncontended; good for < ~1 μs critical sections on dedicated/pinned cores. (In Python the GIL
   makes spinning usually lose.)
5. Pre-touch the data you'll need so cache lines load DRAM → L3 → L1 before the hot path runs, so
   it hits L1 (~90% latency reduction). Trading systems warm during pre-market: walk order-book
   structures (data cache), call handlers with dummy data (instruction cache), `mlock()` pages.
6. When one core changes a page-table mapping (munmap/mprotect/fork), the kernel IPIs ALL cores
   that may have cached it; each stops, flushes TLB entries, and ACKs before the originator
   continues — 5–50 μs stalling every core. Avoid by pre-allocating memory and never freeing in the
   hot path; use huge pages and memory pools.
7. Both trade latency for power. C-states are idle sleep states — waking from deep C6 costs ~100+
   μs before any processing starts. P-states scale frequency, adding ~10–50 μs jitter per
   transition. HFT pins cores at C0 (always active) and P0 (max frequency).
8. A trading system processes millions of events/day, so p99.9 = 1 in 1000 = thousands of slow
   events daily, and clients feel the worst case, not the average. Common tail-latency causes: GC
   pauses, page faults, context switches, C-state wake-up, lock contention, TLB misses, IRQs.

## Testing Concurrent Code
1. Thread interleaving is non-deterministic — the OS scheduler chooses it. A test can pass 10,000
   times and fail on the 10,001st because that run finally hit the one dangerous interleaving. A
   pass proves nothing; a non-reproducible failure is still a real bug.
2. Run the racy operation many times with many threads doing minimal work — more iterations explore
   more scheduling permutations, raising the probability of exposing a race. Run with high
   iteration counts in CI.
3. When threads deadlock the process freezes silently. `faulthandler.dump_traceback()` dumps every
   thread's stack to stderr (you'll see threads stuck on `lock.acquire()`);
   `dump_traceback_later(N)` auto-dumps after N seconds — great for CI timeout diagnosis.
4. Unhandled exceptions in a thread print to stderr and silently kill just that thread. Setting
   `threading.excepthook` (3.8+) to a custom function lets you log/collect/re-raise them so crashed
   threads don't go unnoticed in production.
5. `Barrier`/`Event` remove scheduler randomness by forcing threads into a precise order — e.g.
   inject a hook at the dangerous read-write gap that calls `barrier.wait()`, guaranteeing both
   threads read the old value before either writes, deterministically reproducing a race.
6. Stress tests find unknown races, deterministic tests target known ones, `faulthandler` catches
   hangs, and `threading.excepthook` catches silent thread deaths — use all four together.

## Profiling Concurrent Code
1. `cProfile` profiles only the CALLING thread. To profile worker threads you must enable a
   `cProfile.Profile()` inside each thread (and on 3.13+ only one profiler can be active per
   process, so profile one thread at a time).
2. `asyncio.run(main(), debug=True)` (or `PYTHONASYNCIODEBUG=1`) warns about coroutines that block
   too long without awaiting (>100 ms slow callbacks), coroutines never awaited, and gives detailed
   task tracebacks. It flags e.g. a `time.sleep()` inside async code.
3. `tracemalloc` tracks where memory was allocated (file + line). Start it, take snapshots, and
   compare snapshots over time to find leaks / allocation hotspots in long-running servers.
4. It's a sampling profiler that attaches to a RUNNING process with no code changes: `py-spy top`
   (live thread view), `py-spy record` (flame graph), `py-spy dump` (all thread stacks, like
   jstack). It sees all threads — ideal for spotting ones stuck on `lock.acquire()`/`socket.recv`.
5. Use `perf c2c`: it reports HITM events (a load that hit a cache line in Modified state on
   another core = expensive cross-core transfer). Group by 64-byte cache-line address to find lines
   bouncing between cores, then pad/restructure the data to separate them.
6. Look for: high contention % (threads fighting), long average WAIT (waiting > working), long
   average HOLD (critical section too big). Reduce by shortening critical sections, finer-grained
   locks, reader-writer locks, lock-free structures, thread-local storage, or striped/sharded
   locks.

## Concurrency Model Selection (Review)
1. I/O-bound + many (100+) connections → asyncio (event loop). I/O-bound + few tasks → threading
   (simpler mental model). CPU-bound → multiprocessing / ProcessPoolExecutor (bypass the GIL for
   true parallelism).
2. threading (a single background thread). asyncio can't yield during a blocking C call, so it
   would freeze the event loop; a thread keeps the rest responsive (and the GIL is released around
   the C call).
3. Sharing mutable state without synchronization — classically check-then-act
   (`if k not in d: d[k] = compute()` where two threads both pass the check). Fix: a Lock around
   the compound operation, or a thread-safe structure like `queue.Queue` that internalizes locking.
4. Unbounded thread/process spawning → use pools; shared mutable state without a lock → Lock or
   Queue; threading for CPU-bound work → multiprocessing/C extensions; forgetting to join
   (zombies) → always join / context managers; blocking I/O in the event loop → run_in_executor;
   over-synchronizing → shrink critical sections; ignoring background-task exceptions → check
   result()/callbacks. (Any four.)
5. multiprocessing with a `Manager` or shared memory (`Value`/`Array`) — the GIL blocks true
   parallelism in threads, so processes give the parallelism and Manager/shared-memory give the
   shared state.
6. (1) Profile first — don't guess the bottleneck. (2) Pick the right model via the decision tree.
   (Then: size pools to hardware, batch small tasks, prefer immutable data, use queues for
   backpressure, monitor memory, test under realistic load.)
