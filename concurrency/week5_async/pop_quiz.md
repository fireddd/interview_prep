# Pop Quiz — Python Concurrency, Week 5: Async

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech coroutine-internals`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Coroutine Internals — `day_43_coroutine_internals.py`
1. Why can a generator suspend and resume where a normal function cannot? What object makes it possible?
2. What does `gen.send(value)` do that `next(gen)` cannot, and why must the first call be `send(None)` or `next()`?
3. What does `yield from` give you beyond a manual `for … yield` loop?
4. Spell out the equivalence: what does `await x` compile to under the hood?
5. What makes an object "awaitable"? Name the three kinds.
6. What is the difference between `yield` and `await`, and why did Python split them into separate keywords?
7. In the minimal generator-based scheduler, what are the three pieces, and what happens when a task yields `("sleep", 2.0)`?
8. What is the one-line evolution from generators to `async`/`await` (the key PEPs)?
9. What do `async for` and `async with` desugar into?

## Async Fundamentals & the Event Loop — `day_44_async_fundamentals.py`
1. What is the event loop in one sentence, and how does it drive coroutines?
2. Calling `greet("World")` on an `async def` — what do you get back, and did the body run?
3. Sequential `await a; await b; await c` vs `asyncio.gather(a, b, c)` for three 1-second I/O waits — what are the wall-clock times?
4. Why is calling `time.sleep(5)` inside a coroutine a bug, and what are the three fixes?
5. What is `asyncio.run()` for, and how often do you call it?
6. `create_task(coro)` vs `await coro` — what's the difference in when the coroutine starts?
7. Why does "no preemption between await points" eliminate most data races without locks?
8. Is there any parallelism in asyncio? What kind of workload is it for, and what do you use instead for the other kind?

## Tasks & Gather — `day_45_tasks_and_gather.py`
1. What is the difference between a coroutine and a Task?
2. `gather` with `return_exceptions=False` (default) vs `True` — how does each handle a failure?
3. Does `gather` return results in completion order or input order?
4. When would you reach for `gather` vs `TaskGroup`?
5. What does `task.cancel()` actually do — is the task killed immediately?
6. Inside a task, you catch `CancelledError` to clean up. What must you do next, and why?
7. What does `asyncio.shield()` protect against, and what is its one big limitation?
8. With `shield`, why must you keep a separate reference to the inner task?

## Structured Concurrency (TaskGroup) — `day_46_structured_concurrency.py`
1. What is structured concurrency, and what analogy captures it?
2. What are the two awkward error-handling modes of `gather`, and what's wrong with each?
3. What is the "orphan task" problem, and how does TaskGroup solve it?
4. When one task in a TaskGroup raises, what happens to its siblings, and what gets raised?
5. What is an `ExceptionGroup`, and how does `except*` differ from a normal `except`?
6. Can you mix `except` and `except*` in the same `try` block? What happens to unhandled exceptions in a group?
7. TaskGroup has no `return_exceptions=True`. How do you collect partial results from tasks that succeeded before a failure?
8. In new Python 3.11+ code, which should you prefer and why?

## Async Synchronization Primitives — `day_47_async_sync_primitives.py`
1. If asyncio is single-threaded, why do you ever need a lock?
2. What is the exact code pattern that requires an `asyncio.Lock`?
3. How does `asyncio.Semaphore` differ from `asyncio.Lock`, and what's its classic use case?
4. What does `asyncio.Event` do when it's set — who wakes up?
5. What does `asyncio.Queue` give you that a plain list doesn't (think bounded size)?
6. What is `asyncio.Condition` for, and why does the waiter re-check its predicate?
7. Are these primitives thread-safe? What do you use for threads instead?
8. In the unsafe-deposit demo, why do three concurrent `+100` deposits lose updates without a lock?

## Advanced Async Patterns — `day_48_async_patterns.py`
1. What is an async generator, and how do you define and consume one?
2. What are the two ways to build an async context manager?
3. What does `asyncio.wait_for(coro, timeout)` do when the deadline is hit?
4. In a retry helper, why must you pass a coroutine *factory* rather than a coroutine object?
5. What is the exponential backoff formula, and why add jitter?
6. Without jitter, what failure mode do simultaneous retries cause?
7. Why should every external service call have a timeout?
8. Name the four production async patterns from this lesson in one line each.

## Cancellation & Graceful Shutdown — `day_49_cancellation_and_shutdown.py`
1. When you call `task.cancel()`, when and where is `CancelledError` actually raised?
2. What happens if you catch `CancelledError` and don't re-raise it?
3. If a coroutine is stuck in `time.sleep()` (not `await`), will `cancel()` reach it? Why?
4. `asyncio.wait_for` vs `asyncio.timeout` (3.11+) — what's the key structural difference?
5. What are the five phases of graceful shutdown, in order?
6. What signal cannot be caught, and how do you design around it?
7. In async code, how do you wire a SIGTERM handler to trigger graceful shutdown?
8. Daemon vs non-daemon threads at shutdown — what's the trade-off?
9. What is the standard shutdown-signal object for async workers vs threaded workers?

## I/O Multiplexing — `day_50_io_multiplexing.py`
1. What problem does I/O multiplexing solve that blocking I/O and busy-polling both fail at?
2. What is `epoll` and how does it differ from `select` (complexity, FD limit, scaling)?
3. Why is `select` O(N) per call while `epoll` is O(ready)?
4. What does Python's `selectors` module do, and which backend does it pick per OS?
5. Walk the chain: what happens under the hood when you `await reader.read()`?
6. Why does a CPU-bound coroutine freeze the entire event loop? Tie it to `select()`.
7. Level-triggered vs edge-triggered — what's the difference, and which does asyncio use?
8. What is the reactor (readiness) vs proactor (completion) model, and which OS uses which?

## Async I/O & Streams — `day_51_async_io.py`
1. What pair does `asyncio.open_connection()` return, and what's each half for?
2. How does `asyncio.start_server()` handle multiple clients — threads or coroutines?
3. `writer.write()` vs `await writer.drain()` — why are they split?
4. What's the correct sequence to close a stream cleanly on the writer side?
5. Blocking vs non-blocking I/O — what's the difference, and where does asyncio sit?
6. How does asyncio handle 10,000 concurrent connections on one thread — and why is a coroutine cheaper than a thread?
7. Why does `await reader.readline()` not block the whole program while waiting for data?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Coroutine Internals
1. A generator's call frame (locals + instruction pointer) lives on the HEAP, not the C stack. At `yield`, Python saves the frame and returns to the caller; on `next()`/`send()` it restores the frame and resumes right after the yield. The `gi_frame` object (with `f_locals`, `f_lasti`) is what persists.
2. `next()` only pulls values OUT; `gen.send(value)` pushes a value IN — the `yield` expression evaluates to that value. This two-way channel turns a generator into a coroutine. The first call must be `send(None)`/`next()` because there's no suspended `yield` expression yet to receive a value.
3. `yield from sub` delegates transparently: the caller's `send()`/`throw()` pass straight through to the sub-generator (a "tunnel"), and it captures the sub-generator's return value from `StopIteration.value`. Manual loops do neither.
4. `await x` ≈ `yield from x.__await__()`. Whatever the iterator yields goes to the event loop; whatever the loop sends back becomes the `await` result. `await` is `yield from` plus type checking.
5. Awaitable = (1) a coroutine object from an `async def`, (2) an object with `__await__()` returning an iterator, or (3) an old-style generator decorated with `@types.coroutine`.
6. `yield` marks a generator that produces values for iteration; `await` marks a coroutine that suspends for an I/O result. They were split (PEP 492) because overloading `yield` for both "produce a value" and "suspend for I/O" was confusing; the type system now forbids awaiting a plain generator or iterating a coroutine with `next()`.
7. (1) a collection of tasks (generators), (2) a scheduler that calls `send()`/`next()` on each, (3) logic to interpret yielded requests. On `("sleep", 2.0)` the loop removes the task from the ready queue and pushes it onto a sleeping heap keyed by wake-up time; when the time arrives it moves back to ready.
8. Generators (2.2) → `send`/`throw` (2.5, PEP 342) → `yield from` (3.3, PEP 380) → asyncio + `@coroutine` (3.4) → native `async def`/`await` (3.5, PEP 492).
9. `async for x in it` calls `it.__aiter__()` then repeatedly `await it.__anext__()` until `StopAsyncIteration`. `async with ctx` calls `await ctx.__aenter__()` on entry and `await ctx.__aexit__()` on exit (even on exception).

## Async Fundamentals & the Event Loop
1. A single-threaded scheduler holding a ready queue of coroutines plus a set of I/O watchers (via OS selectors like epoll/kqueue). It picks a ready coroutine, `send()`s to resume it until the next `await`, checks the selector for completed I/O, and moves those coroutines back to ready — repeat.
2. A coroutine OBJECT, not a result — the body has NOT executed. You must `await` it, or pass it to `asyncio.run()` / `create_task()` to actually run it.
3. Sequential ≈ 3.0s (waits stack); `gather` ≈ 1.0s (the three waits overlap, total ≈ the slowest). Roughly a 3× speedup.
4. `time.sleep()` is a blocking syscall that freezes the whole thread — and asyncio runs on one thread, so the entire event loop freezes; no other coroutine or I/O runs. Fixes: `await asyncio.sleep()`, `await asyncio.to_thread()` for unavoidable blocking calls, or use async libraries (aiohttp, aiofiles).
5. It's the bridge from sync to async: creates a loop, runs the coroutine to completion, closes the loop. Call it ONCE at the top level.
6. `await coro` is sequential — the caller suspends until it finishes. `create_task(coro)` schedules it concurrently and returns a Task immediately; the coroutine starts on the NEXT loop iteration, not instantly, and the caller continues.
7. Because a coroutine only yields control at an `await`, all synchronous code between two awaits runs atomically with respect to other coroutines — no other coroutine can interleave there, so shared state can't be corrupted mid-sequence.
8. No parallelism — everything runs on ONE thread. Async is for I/O-bound concurrency (overlapping waits), not CPU-bound parallelism. For CPU-bound work use multiprocessing.

## Tasks & Gather
1. A coroutine is a suspended function (from calling an `async def`) that does nothing until driven. A Task wraps a coroutine and schedules it on the loop so it runs concurrently in the background. A Task is also a Future, so you can `.done()`, `.result()`, `.cancel()` it.
2. `False` (default): the first exception cancels the remaining tasks and propagates — you lose all successful results and see only one error. `True`: no exception is raised; you get a mixed list of results and exceptions to isinstance-check.
3. Input order — `gather` returns results in the SAME ORDER as the inputs, regardless of who finished first. (Use `as_completed` for completion order.)
4. `gather` for simple fan-out where you trust all tasks or need `return_exceptions=True` for best-effort collection. `TaskGroup` (3.11+) when you need structured concurrency: auto-cancel siblings on failure, `except*` handling, and a guarantee that no orphan tasks escape.
5. It requests cancellation, not instant death: it schedules a `CancelledError` to be raised at the task's NEXT `await` point, giving it a chance to run cleanup.
6. Re-raise the `CancelledError` after cleanup. If you swallow it, the cancellation is lost and the task appears to complete normally — almost always a bug.
7. It protects inner work from OUTER cancellation: cancelling the shielded (outer) future does NOT cancel the inner coroutine, which keeps running. Limitation: it only protects one level — if the whole event loop shuts down, the inner task still dies.
8. Because when the outer shield-future is cancelled, the inner task could be garbage-collected if nothing else references it. Keep a reference so you can still `await inner_task` and collect its result.

## Structured Concurrency (TaskGroup)
1. Every concurrent task has a clear OWNER and a BOUNDED LIFETIME, just like a local variable has a scope. Analogy: `with open(f)` guarantees the file closes; `async with TaskGroup()` guarantees every child task is done or cancelled when the block exits. It's replacing `goto` with structured control flow.
2. `return_exceptions=False`: you lose all successful results and see only the FIRST exception. `return_exceptions=True`: you get a mixed list and must isinstance-check every element, easy to miss errors silently.
3. Orphans = tasks created with `create_task` that outlive their creator with no owner — they keep running in the background, unwaited and uncancelled. TaskGroup owns all child tasks; when the `async with` block exits, every child is guaranteed finished or cancelled. No orphans.
4. All siblings are cancelled immediately, and the group collects ALL exceptions (not just the first) and raises them bundled as an `ExceptionGroup`.
5. An `ExceptionGroup` bundles multiple exceptions into one object so all failures are reported. `except*` catches a SUBSET by type and — unlike normal `except` (first-match-wins) — multiple `except*` clauses can each handle different types from the SAME group.
6. No — you cannot mix `except` and `except*` in one `try`. Handled exceptions are removed from the group; any unhandled ones are automatically re-raised.
7. Have each task store its result in a shared collection (and handle its own errors internally, re-raising so the group still knows). Tasks that completed before the failure leave their results behind; ones cancelled mid-flight don't.
8. Prefer `TaskGroup` — it's safer by default: structured lifetime, automatic sibling cancellation, clean `except*` error handling, and no orphaned tasks.

## Async Synchronization Primitives
1. Because coroutines interleave at every `await` point. If you read a variable, `await` something, then write it back, another coroutine can mutate that variable during the await — a logical race (not an OS-level one).
2. A read-modify-await-write on shared state: `tmp = state; await …; state = tmp + x`. Wrap it in `async with lock:` so the whole sequence is serialized.
3. A `Lock` allows exactly one holder (mutual exclusion); a `Semaphore` allows up to N concurrent holders. Classic use: limit concurrency, e.g. at most N HTTP requests in flight at once.
4. `event.set()` wakes ALL coroutines currently blocked on `event.wait()` simultaneously — a broadcast signal (one-shot or repeatable).
5. Backpressure: a bounded `asyncio.Queue(maxsize=N)` makes `put()` block when full and `get()` block when empty — the backbone of producer-consumer without busy-waiting.
6. Predicate-based wait/notify: it wraps a Lock and lets coroutines `wait_for(predicate)` until another coroutine changes state and `notify`/`notify_all`s. The waiter re-checks the predicate on each wakeup to guard against spurious/early wakeups.
7. No — none of them are thread-safe; they coordinate coroutines within a single event loop. For threads use `threading.Lock`, `threading.Event`, etc.
8. Each deposit does `tmp = balance; await sleep; balance = tmp + 100`. All three read the same starting `balance` (0) before any writes back, so their writes overwrite each other — final result is 100, not 300. The lock serializes the read-await-write so each sees the previous update.

## Advanced Async Patterns
1. `async def` + `yield` (PEP 525) — a generator that can `await` between yields. Consume it with `async for`. Great for streaming from async sources lazily without loading everything into memory; they compose like sync generators.
2. Class-based: define `__aenter__` and `__aexit__` (both coroutines). Or decorator-based: `@contextlib.asynccontextmanager` on an `async def` generator — everything before `yield` is enter, after is exit.
3. It wraps the coroutine with a deadline; if the coroutine exceeds the timeout it is CANCELLED and `asyncio.TimeoutError` is raised.
4. A coroutine can only be awaited ONCE. A retry loop needs a fresh coroutine each attempt, so you pass a callable (`lambda: fetch()`) that produces a new coroutine per try; passing an already-created coroutine would fail on the second attempt.
5. `delay = min(base_delay * 2**attempt, max_delay)`. Jitter (e.g. `random.uniform(0, delay)`) spreads retries out so clients that failed together don't all retry at the same instant.
6. The thundering herd: all clients that failed at the same time retry at the same time, re-overloading the recovering server. Jitter randomizes retry timing to reduce that peak contention.
7. External services can hang indefinitely; without a timeout your coroutine (and any caller awaiting it) waits forever. A timeout bounds the wait and lets you fail fast or retry.
8. (1) Async generators for lazy streaming pipelines. (2) Async context managers for async setup/teardown of resources. (3) Timeouts (`wait_for`/`asyncio.timeout`) to prevent hangs. (4) Retry with exponential backoff + jitter for transient failures.

## Cancellation & Graceful Shutdown
1. Not immediately — asyncio schedules `CancelledError` to be raised at the coroutine's NEXT `await` expression. It waits for the coroutine to hit an await, then throws it in there.
2. The cancellation is silently swallowed: the task keeps running and eventually returns a normal result. The caller who requested cancellation sees a completed task instead of a cancelled one — almost always a bug.
3. No. The `CancelledError` can only be delivered at an `await`. Stuck in a synchronous blocking call like `time.sleep()`, the coroutine never reaches an await, so it never sees the cancel.
4. `wait_for` wraps the coroutine in a NEW internal task and cancels that task on timeout. `asyncio.timeout` (3.11+) is a context manager that operates on the CURRENT task — no new task — so it's composable/nestable, and multiple steps can share one deadline budget.
5. (1) Stop accepting new work (close listening sockets). (2) Drain in-flight work with a timeout, cancelling stragglers. (3) Flush/commit buffered writes and pending transactions. (4) Close connections/release resources. (5) Exit with a status code.
6. `SIGKILL` (signal 9) — it can't be caught, blocked, or ignored. Design for it with persistent queues, write-ahead logs, or idempotent operations so interrupted work can be retried.
7. `loop.add_signal_handler(signal.SIGTERM, callback)`; the callback runs in the event-loop thread, so it can safely set an `asyncio.Event` that workers check to trigger the graceful-shutdown drain.
8. Daemon threads (`daemon=True`) are killed automatically when main exits but get NO cleanup (no `finally`, no flush). Non-daemon threads block exit until they finish, so with an explicit stop Event they shut down cleanly. Prefer `daemon=False` + stop event.
9. `asyncio.Event` for async workers (checked between/around awaits); `threading.Event` for threaded workers (checked in the loop / on `get(timeout=…)`).

## I/O Multiplexing
1. Blocking I/O needs one thread per connection (heavy at scale); busy-polling non-blocking sockets wastes CPU spinning. Multiplexing lets ONE thread ask the OS "watch these N sockets, wake me when any is ready," then read only the ready ones — efficient and cheap.
2. `epoll` keeps a kernel-maintained interest list: register FDs once with `epoll_ctl`, and `epoll_wait` returns ONLY the ready FDs — O(ready), no FD limit, scales to millions. `select` copies the whole FD set to the kernel every call, scans all of them (O(N)), and caps at ~1024 FDs.
3. `select` must copy and scan the ENTIRE watched set on every call to find which are ready. `epoll` has the kernel track readiness in a persistent structure and hand back only the ready ones, so cost scales with the number ready, not the number watched.
4. It wraps select/poll/epoll/kqueue behind one portable API and auto-picks the best backend: EpollSelector on Linux, KqueueSelector on macOS/BSD, SelectSelector as fallback elsewhere.
5. The coroutine registers the socket's FD with the selector for `EVENT_READ` and suspends. The event loop calls `selector.select()` — the thread blocks efficiently in the kernel. When data arrives, `select()` returns that FD ready, and the loop resumes the coroutine that was waiting on it.
6. Because it never yields control back to the loop, so the loop never gets to call `selector.select()` — no I/O is dispatched and no other coroutine runs. The whole loop is starved until the CPU work finishes. Offload it with `run_in_executor`.
7. Level-triggered reports a socket ready as long as data remains in the buffer (re-reported every call) — simpler, harder to miss data. Edge-triggered reports readiness ONCE per new arrival — you must drain the buffer fully or you won't be notified again until more data comes; fewer wakeups but trickier. asyncio uses level-triggered.
8. Reactor (readiness) model: the OS tells you WHEN an FD is ready and you do the I/O — epoll/kqueue. Proactor (completion) model: the OS performs the I/O and notifies you when it's DONE — Windows IOCP, used by asyncio's ProactorEventLoop.

## Async I/O & Streams
1. A `(reader, writer)` pair. The `StreamReader` reads bytes from the remote end (`read`, `readline`, `readexactly`); the `StreamWriter` sends bytes (`write`, `drain`, `close`). This is the client side.
2. Coroutines — no threads. For each new client connection it fires the callback as a new coroutine/task; all client handlers run concurrently on the same event loop.
3. `writer.write(data)` only BUFFERS the data (synchronous, no await). `await writer.drain()` flushes the buffer and applies backpressure — it suspends if the write buffer is too full, so a fast producer can't overwhelm a slow socket.
4. `writer.close()` to initiate close, then `await writer.wait_closed()` to wait until it's fully closed.
5. Blocking I/O suspends the thread until the operation completes; non-blocking returns immediately with EWOULDBLOCK if nothing's ready, forcing you to poll or use select/epoll. asyncio combines non-blocking sockets with an event loop: the coroutine suspends at `await reader.read()`, epoll waits for readiness, and it resumes only when data is available — blocking-style code with non-blocking efficiency.
6. One thread plus an OS multiplexer (epoll/kqueue). Each connection is a lightweight coroutine, not a thread. The loop registers all FDs, blocks in `epoll_wait` until any is ready, then resumes only the coroutines whose I/O completed — no thread context switches or lock contention. A coroutine costs ~1 KB vs ~8 MB per thread stack.
7. Because `readline()` is awaitable: at the `await`, the coroutine suspends and yields control to the event loop, which registers the FD and runs other coroutines. It resumes this one only when the OS signals data is ready — so waiting for one connection doesn't stall the rest.
