# Recall — Week 5: Async Concurrency

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week5_async`.

## Day 43 — Coroutine Internals
- Q: What single generator capability makes coroutines possible, and where does the paused state live?
  A: Generators can PAUSE at yield and RESUME later because their call frame
     (locals via f_locals, instruction pointer via f_lasti) lives on the HEAP,
     not the C stack. That suspend/resume is exactly what a coroutine needs to
     wait for I/O and resume when ready.
- Q: `next(gen)` only pulls values out. What turns a generator into a two-way coroutine?
  A: gen.send(value): resumes the generator and makes the `value = yield ...`
     expression evaluate to the sent value, pushing data IN. (gen.throw injects
     an exception at the yield.) The first call must be send(None)/next() to
     advance to the first yield. This is the precursor to the loop sending I/O
     results back into coroutines.
- Q: What is `await x` actually compiled to under the hood?
  A: Roughly `yield from x.__await__()`. Any object with an __await__ returning
     an iterator is awaitable. Whatever that iterator yields goes to the event
     loop; whatever the loop sends back becomes the await result. `await` is
     `yield from` + type checking (yield = generator, await = coroutine).
- Q: In the ~40-line mini event loop, what does a task yield and how does the loop use it?
  A: A task yields a request like ("sleep", N). The loop pops it from the ready
     queue into a sleeping heap keyed by wake time; when time.monotonic() passes
     that deadline it moves the task back to ready and calls task.send(None).
     That scheduler-over-generators IS the core of asyncio.

## Day 44 — Async Fundamentals (Event Loop)
- Q: Calling `greet("World")` on an `async def` prints nothing. Why, and what actually runs the body?
  A: Calling a coroutine function returns a coroutine OBJECT; the body doesn't
     execute yet. You must await it, or schedule it via asyncio.run() /
     create_task(). Un-run coroutines just sit there (and warn if never awaited).
- Q: Describe one full cycle of the event loop — how does it decide what runs next?
  A: It keeps a ready queue of coroutines and a set of I/O watchers (epoll/kqueue
     selector). Each tick: run a ready coroutine via send() until its next await,
     then poll the OS selector for completed I/O/timers and move those coroutines
     back to ready. No preemption between awaits.
- Q: Why is code between two await points "atomic" with respect to other coroutines?
  A: Because scheduling is cooperative — control only yields AT await points.
     Nothing else runs until you await, so a synchronous read-modify-write with
     no await in between can't be interrupted → no lock needed for it.
- Q: Why does `time.sleep(1)` inside a coroutine freeze everything, and what are the two fixes?
  A: time.sleep is a blocking syscall that freezes the thread — and asyncio runs
     on ONE thread, so the loop stops: no other coroutine runs, no I/O dispatches.
     Fix: `await asyncio.sleep()` (yields + registers a timer) or
     `await asyncio.to_thread()` to offload an unavoidable blocking call.

## Day 45 — Tasks, Gather, and Concurrent Execution
- Q: `await coro()` vs `asyncio.create_task(coro())` — what's the difference in when work runs?
  A: `await coro()` is SEQUENTIAL: the caller suspends until coro finishes.
     create_task schedules it to run CONCURRENTLY starting on the next loop
     iteration and returns a Task immediately, so the caller continues; you await
     the Task later to collect the result.
- Q: A coroutine vs a Task — what's the precise distinction?
  A: A coroutine is a suspended function that does nothing until driven. A Task
     wraps a coroutine and schedules it on the loop so it runs in the background.
     A Task is also a Future, so you can call .done()/.result()/.cancel().
- Q: task.cancel() doesn't kill instantly. What actually happens and when?
  A: It schedules a CancelledError to be raised at the task's NEXT await point,
     giving it a chance to run cleanup. If the coroutine is stuck in a
     non-async blocking call it never sees the cancel. Always re-raise
     CancelledError after cleanup.
- Q: What does asyncio.shield protect against, and what's the sharp edge?
  A: It protects an inner awaitable from OUTER cancellation — cancelling the
     shielded future doesn't cancel the inner work, which keeps running. Sharp
     edges: keep a reference to the inner task (or it's GC'd), and shield doesn't
     survive event-loop shutdown.

## Day 46 — Structured Concurrency (TaskGroup)
- Q: What's the "unstructured lifetime" problem with create_task + gather that TaskGroup fixes?
  A: Tasks created with bare create_task have no clear owner — if the creator
     returns or raises early, they're ORPHANED and keep running in the background
     with no one awaiting them or cancelling them on error.
- Q: What does a TaskGroup guarantee when its `async with` block exits?
  A: Every task created inside is DONE — succeeded, raised, or was cancelled. No
     task escapes the scope. If any task raises, the group cancels all siblings
     and raises an ExceptionGroup collecting ALL failures (not just the first).
- Q: How does `except*` differ from a normal `except` when handling an ExceptionGroup?
  A: except* matches a SUBSET of the group by type, and MULTIPLE except* clauses
     can each handle different types from the same group (not first-match-wins).
     Handled types are removed; unhandled ones auto-re-raise. You can't mix
     except and except* in one try.
- Q: TaskGroup cancels siblings on failure, so how do you still collect partial results?
  A: There's no return_exceptions=True equivalent. Have each task store its own
     result in a shared collection as it completes (and handle its error
     internally, re-raising so the group still knows). Tasks that hadn't finished
     when cancellation hit produce no result.

## Day 47 — Async Synchronization Primitives
- Q: If asyncio is single-threaded, why would you ever need an asyncio.Lock?
  A: Coroutines interleave at every await. A read-modify-AWAIT-write pattern lets
     another coroutine mutate the shared variable during the await → a logical
     race (lost update). asyncio.Lock serializes across awaits. Purely
     synchronous sections between awaits need no lock.
- Q: Why can't you use a threading.Lock to guard state shared between coroutines?
  A: asyncio primitives (Lock/Event/Semaphore/Queue) are NOT thread-safe — they
     coordinate coroutines within one event loop and integrate with await. A
     threading.Lock would block the whole loop thread instead of yielding.
     Use threading.* only for real OS threads.
- Q: asyncio.Event.set() vs releasing a Lock — how many waiters wake?
  A: Event.set() wakes ALL coroutines blocked on event.wait() at once (broadcast
     signal/flag). A Lock hands off to exactly one waiter. Use Event for
     one-to-many signaling.
- Q: What does asyncio.Condition add over a plain Lock, and why re-check the predicate?
  A: It combines a Lock with wait/notify. `await cond.wait_for(predicate)` sleeps
     until notified AND the predicate is true, re-checking on each wakeup to guard
     against spurious/early wakeups where the condition isn't actually satisfied.

## Day 48 — Advanced Async Patterns
- Q: What does an async generator (async def + yield) let you do that a normal generator can't?
  A: await between yields — stream from async sources lazily, one item at a time,
     without loading everything into memory. Consume with `async for`, and
     compose them (one async gen consuming another) into lazy pipelines.
- Q: asyncio.wait_for(coro, timeout) — what happens to the coroutine on timeout?
  A: wait_for wraps the coroutine in a NEW internal task; on timeout it cancels
     that task and raises asyncio.TimeoutError. Essential for bounding calls to
     unresponsive external services.
- Q: In a retry helper you must pass a coroutine FACTORY, not a coroutine. Why?
  A: A coroutine object can only be awaited ONCE. To retry you need a fresh
     coroutine per attempt, so you pass a callable (e.g. `lambda: fetch()`) that
     produces a new coroutine each time.
- Q: Why add random jitter to exponential backoff?
  A: Without it, all clients that failed at the same instant retry at the same
     instant (thundering herd), re-overloading the recovering server. Jitter
     (random.uniform(0, delay)) spreads retries across the backoff window,
     lowering peak contention.

## Day 49 — Cancellation, Timeouts, and Graceful Shutdown
- Q: What's the difference between asyncio.wait_for and asyncio.timeout (3.11+) in HOW they apply a deadline?
  A: wait_for wraps the coroutine in a NEW task and cancels that task on timeout.
     asyncio.timeout is a context manager that operates on the CURRENT task, so
     it composes/nests (tightest deadline wins) and can cover multiple awaits
     sharing one budget.
- Q: What breaks if you catch CancelledError and don't re-raise?
  A: The cancellation is silently swallowed — the task continues and returns a
     normal result. The caller who requested cancellation sees a completed task
     instead of a cancelled one. Almost always a bug; re-raise after cleanup.
- Q: State the five-phase graceful-shutdown ordering and why the order matters.
  A: (1) stop accepting new work (close sockets), (2) drain in-flight work with a
     timeout (cancel stragglers), (3) flush/commit buffered writes and
     transactions, (4) close connections/release resources, (5) exit with status.
     Wrong order risks data loss, leaks, or zombies.
- Q: SIGKILL can't be caught — how do you design for it, and what won't run on it?
  A: Design for abrupt death with persistent queues, write-ahead logs, and
     idempotent operations so interrupted work can be retried. atexit and signal
     handlers do NOT run on SIGKILL (or os._exit()); only catchable signals like
     SIGTERM let you trigger graceful shutdown.

## Day 50 — I/O Multiplexing (The Engine Under asyncio)
- Q: I/O multiplexing sits between two bad options — what are they, and what does it fix?
  A: Between thread-per-connection (blocking, heavy at scale) and non-blocking +
     busy-polling (burns CPU spinning on EWOULDBLOCK). Multiplexing says "OS,
     watch these N sockets, wake me when any is ready" — one thread blocks
     efficiently in the kernel, then reads only ready FDs.
- Q: epoll/kqueue vs select — what's the complexity difference and why?
  A: select copies the whole FD set to the kernel each call and scans all of them
     → O(N), ~1024 FD limit. epoll/kqueue keep a persistent kernel interest list
     (register once) and return ONLY ready FDs → O(ready), scaling to millions.
- Q: Concretely, what does the event loop do when you `await reader.read()`?
  A: The coroutine registers the socket FD with the selector for EVENT_READ and
     suspends. The loop calls selector.select() and blocks in the kernel; when
     data arrives select() returns that FD ready, and the loop resumes the
     waiting coroutine. This is why a CPU-bound coroutine (never reaching
     select()) starves the loop.
- Q: Level-triggered vs edge-triggered readiness — what must your code do differently for edge?
  A: Level-triggered (asyncio default) re-reports ready as long as data remains
     in the buffer — simpler. Edge-triggered (epoll EPOLLET) reports ONCE per new
     arrival, so you must drain the buffer in a loop until EWOULDBLOCK or you'll
     miss data. Edge = fewer wakeups, more complex code (nginx-style).

## Day 51 — Async I/O: Networking and Streams
- Q: How does asyncio give "the illusion of blocking code with non-blocking efficiency"?
  A: The coroutine suspends at `await reader.read()`; under it, the socket is
     non-blocking and the loop uses epoll to wait for readiness, resuming the
     coroutine only when data is available. You write straight-line code; the
     loop handles the multiplexing.
- Q: Why can asyncio hold 10,000 connections on one thread when threads can't?
  A: Each connection is a lightweight coroutine (~1 KB) vs a thread (~8 MB stack).
     The loop registers all FDs with epoll, blocks in epoll_wait, and resumes
     only the coroutines whose I/O completed — no thread context switches, no
     lock contention.
- Q: writer.write() vs await writer.drain() — what's the split, and why does drain matter?
  A: write() just BUFFERS bytes synchronously (no await). drain() awaits until the
     OS write buffer has flushed — it's the backpressure point that stops your
     app from outrunning the network by piling unbounded data in the send buffer.
- Q: In asyncio.start_server, how are multiple clients handled concurrently with zero threads?
  A: start_server invokes the handler callback as a NEW coroutine (task) per
     client connection. All client handlers run concurrently on the same event
     loop, interleaving at their awaits — no threads, shared state (e.g. a set of
     writers) needs no locks.
