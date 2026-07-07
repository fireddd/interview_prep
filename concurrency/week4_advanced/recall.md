# Recall — Week 4: Advanced Concurrency

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week4_advanced`.

## Day 27 — GIL Deep Dive
- Q: The GIL is a mutex, but WHY does CPython need it — what does it actually protect?
  A: Reference counting. Every object has an ob_refcnt that mutates on
     assignment/call/return. Without the GIL two threads doing Py_DECREF
     concurrently could both drop it to 0 and double-free. The GIL serializes
     bytecode so refcount ops are safe without per-object atomics.
- Q: Threading gives NO speedup for CPU work but real speedup for I/O work. What single mechanism explains both?
  A: The GIL is released around blocking C calls (socket recv/send, file I/O,
     time.sleep) via Py_BEGIN_ALLOW_THREADS. I/O-bound threads run while others
     wait; CPU-bound threads all need the GIL to run bytecode, so they serialize.
- Q: `dis.dis` shows `counter += 1` is several bytecodes. Why does that make it a race even under the GIL?
  A: It compiles to LOAD / LOAD_CONST / BINARY_OP / STORE. The GIL can release
     between any two bytecodes, so a switch between LOAD and STORE lets another
     thread read the stale value → lost update. The GIL makes single bytecodes
     atomic, not compound statements.
- Q: Is `sys.setswitchinterval()` a knob for fixing races? What does it actually change?
  A: No. It changes scheduling fairness/overhead (default 5 ms), not correctness.
     Smaller interval = more switches = MORE lost updates in a race. Always use
     locks; the interval is never a correctness tool.

## Day 28 — Multiprocessing
- Q: How does multiprocessing bypass the GIL, and what is the cost of that?
  A: Each Process gets its own interpreter and memory space, so each has its own
     GIL → true multi-core parallelism. Cost: higher startup overhead and no
     shared state — IPC requires pickling (serialization).
- Q: fork vs spawn — what's the mechanism of each and why does macOS default to spawn?
  A: fork clones the parent via copy-on-write (fast, but clones locks/threads/FDs
     in possibly-bad states → deadlocks). spawn starts a fresh interpreter and
     re-imports the module (safe with threads/GUI/CUDA, but slower and args must
     be picklable). macOS/Windows default to spawn for safety.
- Q: When do you reach for Value/Array vs a Manager dict, and what's the tradeoff?
  A: Value/Array live in shared memory with a built-in lock — fast, for simple
     counters/fixed buffers. Manager runs a server process holding real Python
     objects; proxies forward every access via IPC — arbitrary types but slow
     (an IPC round-trip per operation).
- Q: Why must multiprocessing code sit under `if __name__ == "__main__"`?
  A: On spawn systems each child re-imports the module. Without the guard, that
     re-import re-runs the process-spawning code, recursively spawning processes
     forever.

## Day 29 — Threads vs Processes (Quantitative)
- Q: 8 cores, 8 units of work. Which wins for CPU-bound: 1 proc × 8 threads or 8 procs × 1 thread? Why?
  A: 8 processes. With threads the GIL serializes all 8 → ~1x (one core). Each
     process has its own GIL → ~7-8x. For I/O-bound the answer flips: 1 proc ×
     8 threads wins (GIL released during I/O, ~800 KB vs ~240 MB).
- Q: State the Brian Goetz formula for thread count and what each term means.
  A: N_threads = N_cpu × U_cpu × (1 + W/C). N_cpu = cores, U_cpu = target
     utilization (~0.8), W = wait time, C = compute time per task. Pure CPU
     (W/C=0) → N_cpu; web scraper (W/C=20) → ~130 threads.
- Q: With 10% serial code, why can't 8 workers give 8x? Name the law and the ceiling.
  A: Amdahl's Law: speedup = 1 / (s + (1-s)/N). 10% serial → 1/(0.1+0.9/8) ≈
     4.7x, and even N=∞ caps at 1/0.1 = 10x. Optimize the serial fraction
     (locks, aggregation, setup) FIRST.
- Q: You have 8 logical cores (4 physical + HT). How many process-pool workers for CPU work, and why not 8?
  A: 4 (physical cores). HT siblings share the same ALU/FPU/L1/L2 — they give
     ~0-30% for CPU work, not 2x. Two CPU-bound threads on HT siblings contend
     for the same execution units.

## Day 30 — Python Internals Deep Dive
- Q: Why is a Python int 28 bytes when a C long is 8? Break it down.
  A: ob_refcnt (8) + ob_type (8) + ob_size (8) + one digit (4) = 28. Ints are
     arbitrary-precision, so ob_size tracks the digit count. Every object pays
     ≥16 bytes just for refcount + type pointer.
- Q: What happens when you append to a full list, and why is append still amortized O(1)?
  A: Python allocates a new array ~12.5% larger (new_alloc = (n>>3) + (6 if n≥9
     else 3) + n), copies all pointers, frees the old. The copy cost is spread
     across the appends that filled the old array → amortized O(1).
- Q: Refcounting frees objects immediately, so why does Python ALSO need a cyclic GC?
  A: Refcounting can't reclaim reference cycles (a→b→a): each has refcount 1 from
     the other, never hitting 0. The generational cyclic GC (gen 0/1/2) traces
     and collects these. It's the source of stop-the-world tail-latency pauses.
- Q: What does `gc.freeze()` before fork() buy you, and who uses it?
  A: It moves all current objects to a permanent generation the GC never scans.
     Without it, GC traversal touches object pages and triggers copy-on-write,
     duplicating memory across forked children. Instagram/Discord use it for
     pre-fork memory savings.

## Day 31 — Asyncio (Cooperative Concurrency)
- Q: Asyncio needs no locks for shared state — why? And what's the catch?
  A: Everything runs on ONE thread with cooperative scheduling; a coroutine has
     exclusive control between await points, so no preemption → no data races.
     The catch: a coroutine that blocks WITHOUT awaiting (e.g. time.sleep)
     freezes the entire event loop.
- Q: Concurrency vs parallelism — where does asyncio sit and where does multiprocessing sit?
  A: Concurrency = interleaving independent tasks (asyncio, one thread, at await
     points). Parallelism = simultaneous execution on multiple cores
     (multiprocessing). asyncio is concurrent but NOT parallel; multiprocessing
     is both.
- Q: gather with return_exceptions=False vs True — what changes on failure?
  A: False (default): the first exception propagates to the caller (others keep
     running but you lose their results at the call site). True: exceptions come
     back as elements in the results list, so one failure doesn't lose the rest.
- Q: What does a Semaphore give you that a Lock doesn't in async code?
  A: A Lock permits exactly one holder; a Semaphore(N) permits up to N concurrent
     holders. Used to cap concurrency — e.g. at most 3 API calls in flight —
     via `async with sem`.

## Day 32 — Deadlock Detection
- Q: What structure models deadlocks, and what graph property proves one exists?
  A: A wait-for graph: nodes = threads, edge A→B means "A waits for a resource B
     holds." A deadlock exists iff the graph contains a CYCLE.
- Q: How do you detect the cycle, and what's the complexity?
  A: DFS with three-color marking (white/gray/black). Reaching a GRAY node (one
     on the current DFS path) means a back-edge → cycle. O(V + E).
- Q: Timeout-based detection is imprecise — why use it anyway over graph-based?
  A: `lock.acquire(timeout=N)` returning False signals a probable deadlock. It
     doesn't prove a cycle (can false-positive under load) but is simple,
     language-portable, and breaks the circular wait so threads can back off and
     retry. Graph-based is precise but higher overhead.
- Q: Name the four deadlock PREVENTION strategies (vs detection).
  A: (1) Consistent global lock ordering, (2) timeout + backoff on acquire,
     (3) a single coarse lock instead of many fine ones, (4) lock-free designs
     (queues, actors) that remove the possibility structurally.

## Day 33 — Lock-Free Concepts
- Q: What makes an algorithm "lock-free," and how does a CAS retry loop qualify?
  A: Lock-free = at least ONE thread makes progress in finite steps even if
     others stall. CAS(addr, expected, desired) atomically swaps only if the
     value matches. A CAS-retry loop is lock-free because a CAS failure means
     some other thread succeeded → global progress.
- Q: Lock-free vs wait-free vs lock-based — rank them by guarantee.
  A: Wait-free (strongest): EVERY thread finishes in bounded steps. Lock-free:
     at least one makes progress. Lock-based (weakest): neither — a suspended
     lock-holder blocks everyone.
- Q: What is the ABA problem and the standard fix?
  A: In a CAS loop the value goes A→B→A; CAS sees A and succeeds, but the
     underlying state changed (e.g. a node was freed and reallocated). Fix:
     attach a monotonic version tag, so (A,1) ≠ (A,3) even though the value
     matches.
- Q: Why is `queue.SimpleQueue.put()` faster than `queue.Queue.put()`?
  A: SimpleQueue's put relies on GIL-atomic deque.append and takes no lock (also
     reentrant, safe in signal handlers); only get() locks. Queue locks on both
     sides and supports maxsize/task_done/join.

## Day 34 — concurrent.futures Advanced
- Q: In which thread does an add_done_callback run, and what's the gotcha?
  A: In the WORKER thread that completed the future (or the calling thread if the
     future is already done). So you must protect shared state in the callback,
     and exceptions inside callbacks are silently swallowed — wrap in try/except.
- Q: wait() has three return_when modes — when do you use each?
  A: FIRST_COMPLETED: react to the fastest result (racing backends).
     FIRST_EXCEPTION: fail fast when any task raises. ALL_COMPLETED: block until
     everything finishes. wait() partitions futures into (done, not_done).
- Q: How can unhandled exceptions from a pool vanish, and how do you surface them?
  A: A worker exception is captured and only re-raised when you call
     future.result(). If you never call result() or exception(), it disappears
     silently. Always read your futures (result() re-raises, exception() returns
     the object).
- Q: In recursive fork/join with a thread pool, what causes a deadlock?
  A: Pool exhaustion: if all pool threads block on `.result()` of tasks they
     submitted, no thread is free to run those sub-tasks → deadlock. Fix: raise
     max_workers or bound recursion depth.

## Day 35 — Concurrency Patterns for System Design
- Q: Fan-out/fan-in is the basis of map-reduce — what's the key design constraint on the merge?
  A: Split into N independent sub-tasks (fan-out), run in parallel, merge
     (fan-in). The partition must let partial results combine associatively so
     the fan-in merge is order-independent and correct.
- Q: A circuit breaker has three states — trace the transitions and what triggers each.
  A: CLOSED (normal) → OPEN after failure_threshold failures (reject instantly).
     After a cooldown → HALF_OPEN (let one probe through). Probe success →
     CLOSED; probe failure → OPEN. Prevents hammering a failing dependency and
     cascading failures.
- Q: Scatter-gather lowers tail latency — what does it trade to get that?
  A: It sends the same request to multiple backends and takes the fastest reply.
     It trades extra/redundant compute (all backends do the work) for lower p99
     latency.
- Q: In a queue-based pipeline, where does backpressure come from "for free"?
  A: Bounded queues between stages: a fast stage blocks on put() when the queue
     is full until the slow stage drains it. The queue IS the backpressure — no
     extra coordination logic needed. Sentinels signal shutdown.

## Day 36 — Backpressure Deep Dive
- Q: Why is an unbounded queue described as "deferred OOM"?
  A: If the producer outpaces the consumer, items pile up in memory forever; RSS
     climbs linearly until the OS OOM-kills the process. An infinite buffer just
     postpones the failure.
- Q: Three dropping strategies for when blocking the producer is unacceptable — name and contrast them.
  A: Tail drop (reject newest via put_nowait + catch Full). Head drop (evict
     oldest to keep freshest data). RED (Random Early Detection): probabilistic
     drop that ramps up as fill ratio climbs past a threshold, spreading drops
     instead of a cliff-edge at capacity.
- Q: How does load shedding differ from dropping, and what's its advantage?
  A: Load shedding rejects work at the ENTRY point (HTTP 503) before it's
     buffered, rather than buffering then dropping. The caller gets an immediate
     signal to retry/fail-fast, and no memory is wasted on doomed work.
- Q: Give two examples of backpressure already built into real systems.
  A: TCP flow control (receiver's advertised window caps unacked bytes in
     flight); Kafka consumer lag; asyncio.StreamWriter.drain() (suspends until
     the OS write buffer flushes); reactive-streams demand signal.

## Day 37 — The Actor Model
- Q: How does the actor model make data races structurally impossible?
  A: Each actor has PRIVATE state, communicates only via async messages, and
     processes one message at a time. State is never shared, so there's nothing
     to race on — no locks/mutexes/conditions needed. It turns a spatial problem
     (shared memory) into a temporal one (sequential mailbox).
- Q: What's the tradeoff of actors vs shared-state + locks?
  A: Shared state: fast direct memory access, tight coupling, hard correctness
     (deadlocks/races). Actors: slower per-op (message serialization), loose
     coupling, easy correctness by structure. Actors also give fault isolation
     and network distribution.
- Q: What is the "let it crash" philosophy and how do supervisors implement it?
  A: Don't defensively guard every bug; let actors crash and have a SUPERVISOR
     restart them to a clean state. one-for-one: restart only the crashed child
     (independent children). one-for-all: restart all children (interdependent
     state). Supervisors form a tree.
- Q: Why is Python's multiprocessing "essentially actor-like"?
  A: Each process = private memory (private state), communicates via Queue/Pipe
     (messages), no shared mutable state. Difference: actors are a conceptual
     model (threads/coroutines/processes); processes are an OS mechanism with
     higher overhead but true parallelism.

## Day 38 — Hybrid Concurrency
- Q: For "download → parse → DB-write," why does no single concurrency model win, and what do you assign each stage?
  A: Three different bottlenecks. Download = I/O-bound → asyncio; parse =
     CPU-bound → ProcessPoolExecutor (bypass GIL); DB-write = blocking I/O →
     ThreadPoolExecutor. Match each stage's tool to its bottleneck.
- Q: What does `loop.run_in_executor()` solve, and why is it necessary?
  A: It runs a BLOCKING function in a thread/process pool and returns an
     awaitable Future. Necessary because calling a blocking function directly in
     a coroutine freezes the whole event loop — it's the bridge between async and
     sync worlds.
- Q: In a hybrid pipeline, what do bounded queues between stages give you beyond just data flow?
  A: Overlap (stage 2 processes item 1 while stage 1 downloads item 2),
     backpressure (slow processing pauses downloads when the queue fills), and
     decoupling (each stage scales independently).
- Q: `asyncio.to_thread()` vs `run_in_executor()` — what's the limitation of to_thread?
  A: to_thread (3.9+) is shorthand for run_in_executor with the DEFAULT thread
     pool. It only works with threads — for a ProcessPoolExecutor you must use
     run_in_executor explicitly.

## Day 39 — Low-Latency Concurrency Patterns
- Q: Why do HFT systems use huge pages? Quantify the benefit.
  A: To slash TLB misses. A ~64-entry L1 TLB covers 64×4 KiB = 256 KiB with
     normal pages but 64×2 MiB = 128 MiB with 2 MiB huge pages — ~512x more
     coverage. A TLB miss costs a ~10-100 ns 4-level page-table walk.
- Q: What does CPU pinning prevent, and what two things migration costs?
  A: os.sched_setaffinity() locks a thread to a core, preventing OS migration.
     Migration means cold L1/L2 cache on the new core and a TLB flush → ~5-10 µs
     spike. Combine with isolcpus= and IRQ affinity to fully isolate a core.
- Q: When is a spin lock faster than a blocking lock, and when does it backfire?
  A: Spin lock wins for <1 µs critical sections on dedicated/pinned cores: no
     syscall, ~10-100 ns vs ~1-10 µs for a blocking lock's context switch. It
     backfires under the GIL or on oversubscribed cores, where busy-waiting just
     burns cycles another thread needs.
- Q: Why is average latency "nearly meaningless" in HFT, and what causes tail spikes?
  A: Clients experience the worst case, not the average; millions of events/day
     means p99.9 = thousands of slow events. Tail causes: GC pauses, page faults,
     context switches, C-state wake-up (100+ µs), lock contention, TLB misses,
     IRQs. Measure with histograms.

## Day 40 — Testing and Debugging Concurrent Code
- Q: Why is a concurrent test passing 10,000 times NOT proof of correctness?
  A: Thread interleaving is non-deterministic — the OS picks the schedule. A bug
     only manifests on the one dangerous interleaving; you may simply not have
     hit it yet. It could fail on run 10,001.
- Q: Stress testing vs deterministic testing — what does each find, and how?
  A: Stress: run many trials × many threads to explore more schedules and expose
     UNKNOWN races probabilistically. Deterministic: use Barrier/Event and
     injected sync hooks to force the exact interleaving that triggers a KNOWN
     bug, making a flaky test reliable.
- Q: How do faulthandler and threading.excepthook each save you, and from what failure mode?
  A: faulthandler.dump_traceback[_later]() dumps every thread's stack — for
     silent deadlocks where the process just freezes. threading.excepthook (3.8+)
     intercepts unhandled thread exceptions that otherwise print and silently
     kill the thread unnoticed.

## Day 41 — Profiling and Debugging Tools
- Q: cProfile on a threaded program misses worker time — why, and what's the fix?
  A: cProfile profiles only the CALLING thread. To profile workers you must
     enable a profiler INSIDE each worker thread (one at a time — 3.13+ allows
     only one active cProfile per process).
- Q: What does asyncio debug mode (debug=True) catch that normal runs hide?
  A: Slow callbacks/coroutines that run >100 ms without awaiting (e.g. a
     time.sleep blocking the loop), coroutines that were never awaited, and
     detailed task tracebacks. Also enabled via PYTHONASYNCIODEBUG=1.
- Q: Why is py-spy the go-to production profiler, and what's it best at spotting?
  A: It's a sampling profiler that attaches to a RUNNING process with no code
     changes, sees all threads, and produces flame graphs. Best for spotting
     threads stuck on lock.acquire() or socket.recv() and understanding
     contention in production.
- Q: What tool detects false sharing, and what event does it report?
  A: perf c2c. It reports HITM events (Hit In Modified — a load that found the
     cache line Modified on another core = an expensive cross-core transfer).
     Group by 64-byte cache-line address to find which lines bounce, then pad or
     restructure.

## Day 42 — Review and Capstone
- Q: Walk the decision tree: I/O-bound work — when threads vs when asyncio?
  A: I/O-bound + many (100+) concurrent connections → asyncio (event loop, one
     thread; scrapers/chat/gateways). I/O-bound + a handful of tasks → threading
     (simpler mental model). Must call blocking C libs → threading.
- Q: What's the single most common concurrency bug, and the canonical fix?
  A: Sharing mutable state without synchronization — the check-then-act race:
     `if key not in dict: dict[key] = compute()`, where two threads both pass the
     check before either writes. Fix: a Lock around the compound operation, or a
     thread-safe structure (queue.Queue) that internalizes the locking.
- Q: Name three anti-patterns from the checklist and their fixes.
  A: (1) Unbounded thread/process spawning → use pools. (2) Threading for
     CPU-bound work (GIL) → multiprocessing/C extensions. (3) Blocking I/O inside
     the event loop → run_in_executor. Also: forgetting join(), over-locking,
     ignoring background-task exceptions.
- Q: What's the first rule of the performance checklist, and why does it come first?
  A: Profile first — don't guess the bottleneck. Picking a concurrency model,
     pool size, or optimization before measuring wastes effort on the wrong
     stage; Amdahl's Law says the serial fraction dominates, so you must find it.
