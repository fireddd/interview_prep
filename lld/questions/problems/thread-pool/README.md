# Thread Pool Executor

> Fixed workers, a bounded queue, a future per task, and a policy for the moment the queue is full.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/thread-pool)

## Problem

You are building the executor that everything else in the service runs on. Callers hand it a
callable and get back a handle; some fixed number of worker threads pull work off a queue and run
it; the handle eventually holds a value or an exception. That is `submit(fn) -> Future`, and every
serious server has one because creating a thread per request is how you turn a traffic spike into
an out-of-memory crash.

The design content is not the worker loop — that is ten lines. It is the four decisions around it.
How many threads, which is a capacity question. How deep the queue, which is a latency question:
an unbounded queue never rejects anything and therefore converts overload into unbounded memory
and unbounded latency, which is strictly worse than failing fast. What happens when the queue is
full, which is a policy question with at least three defensible answers — refuse, make the
submitter run it, or throw away the stalest item — and which must be pluggable because the right
answer depends on whether the work is a payment or a temperature reading. And what shutdown means,
which is really two operations: finish what is queued, or abandon it.

Then there is the part candidates consistently get wrong, which is what happens when a task
raises. If the exception escapes the worker's run loop, the worker dies, the pool silently shrinks
to nothing, and the symptom appears an hour later as "the service stopped doing background work."
The exception has to be caught at the boundary and stored in the future, so it resurfaces in
whatever thread asks for the result. That single `try/except` around `fn(*args)` is the difference
between a pool and a time bomb.

## Requirements

### Functional

1. `submit(fn, *args, **kwargs)` returns a `Future` immediately, without blocking the caller.
2. The future carries the result, or the exception the task raised, re-raised in the calling
   thread when `result()` is called.
3. `result(timeout)` blocks with a deadline and raises rather than waiting forever.
4. A queued task can be cancelled; a running task cannot, and the API must say so honestly.
5. Completion callbacks fire once, run outside the future's lock, and run immediately if
   registered after the future has already settled.
6. The work queue has a fixed capacity, and a pluggable `RejectionPolicy` decides overflow:
   abort, caller-runs, discard-oldest or discard.
7. Graceful shutdown refuses new work and drains the queue; immediate shutdown refuses new work,
   cancels everything queued and returns the abandoned tasks.
8. A task that raises must not kill its worker, and the pool must keep its thread count.
9. Expose counters — submitted, completed, failed, rejected, discarded, caller-ran, peak queue
   depth — because a pool you cannot observe is a pool you cannot size.

### Non-functional

Concurrency at most `pool_size` tasks at any instant, verified rather than assumed. Bounded memory:
the queue capacity is the hard limit on in-flight work and there is no unbounded structure
anywhere. Shutdown must terminate: every worker joins within a deadline, and the workers are
daemon threads so a wedged task can never prevent interpreter exit. `submit` must be cheap — one
lock acquisition for the state check plus the queue's own condition — because it is on the caller's
hot path. Every wait in the system takes a timeout.

### Out of scope

Dynamic pool sizing with core and maximum thread counts and idle reaping, which is a real feature
of production pools and a distraction here. Work stealing between per-worker deques, which is what
you build when task submission itself becomes the contention point. Priorities, which turn the
queue into a heap and introduce starvation. Process pools and the pickling constraints that come
with them. Async/await, which solves a different problem in a different way. Retries, which belong
to the caller or to a scheduler layered on top.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `FutureState` | Pending, running, completed, failed, cancelled — the future's state machine. |
| `Future` | One-shot slot for a result or exception, with waiting, cancellation and callbacks. |
| `Task` | Command object: the callable, its arguments, and the future to fill in. |
| `BoundedTaskQueue` | Blocking deque with a capacity, plus `discard_oldest` and `drain`. |
| `RejectionPolicy` | Interface invoked when the queue refuses a task. |
| `AbortPolicy` | Raises `RejectedExecutionError`; the caller learns it is over capacity. |
| `CallerRunsPolicy` | Runs the task in the submitting thread — real backpressure. |
| `DiscardOldestPolicy` | Evicts the head and retries, for staleness-sensitive work. |
| `DiscardPolicy` | Drops the new task silently; cheapest and easiest to regret. |
| `Worker` | A daemon thread looping on the queue until the pool drains or stops. |
| `ExecutorState` | Running, shutdown, stopping, terminated. |
| `PoolStats` | Submitted, completed, failed, rejected, discarded, caller-ran, peak depth. |
| `ThreadPoolExecutor` | Facade: submit, map, the lifecycle, and the rejection hand-off. |
| `wait_all` | Blocks on a batch of futures with one shared deadline. |
| `until` | Demo helper that polls a condition to a deadline instead of sleeping. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two types cross the boundary: the executor you construct, and the `Future` every submission hands
back. The queue, the workers and the rejection policy's internals are not part of this contract.

### `submit(fn, *args, **kwargs) -> Future[T]`
Queue work. Returns immediately with a handle.

- **Caller must** not depend on `submit` being non-blocking: with a caller-runs rejection policy an
  overflowing queue executes `fn` **on the calling thread** before returning a settled future. This
  is the one place the pool deliberately breaks the "submit is cheap" expectation, and it is the
  reason the policy is a constructor argument rather than a default.
- **Guarantees** the returned future settles exactly once, into completed, failed or cancelled.
  `fn` runs on at most one thread, and at no instant do more than `pool_size` submitted callables
  run concurrently.
- **Guarantees** a callable that raises settles the future as *failed*, never kills its worker, and
  never shrinks the pool. The exception is re-raised in whichever thread calls `result()`.
- **Raises** `ExecutorShutdownError` if either shutdown has begun — the work is not queued and no
  future exists. `RejectedExecutionError` if the queue is full and the policy aborts; the task is
  discarded and the rejection is counted.
- Under a discard policy the call **returns a future that never settles**. That is the honest
  description of "silently dropped", and it is why discard is the easiest policy to regret.

### `map(fn, items) -> list[Future[T]]`
`submit` per item, in order. Returns futures, **not results** — the caller decides where to block.
Not atomic: if the queue overflows partway, the earlier submissions stand and the later ones are
rejected or discarded individually.

### `shutdown(wait=True, timeout=2.0) -> None`
Graceful stop — **drain**.

- **Guarantees** no further work is accepted, and every task already on the queue is executed.
  Nothing queued is abandoned.
- **Idempotent**: a second call on an already-shut-down pool is a no-op and never demotes a
  `shutdown_now` back to draining.
- **Does not** guarantee termination when it returns. With `wait=True` it waits up to `timeout`;
  if a task blocks past that, workers are still alive and only `await_termination` will tell you.

### `shutdown_now(timeout=2.0) -> list[Task]`
Immediate stop — **cancel**. Returns the tasks it abandoned.

- **Guarantees** every task still on the queue is removed and its future is settled as cancelled,
  so no caller blocked in `result()` waits forever for work that will never run. Those futures
  raise `CancelledError`.
- **Guarantees nothing about work already running.** A task a worker has claimed runs to
  completion and settles normally. Python offers no safe thread interruption; a "cancel" that
  claimed otherwise would be a lie. An immediate shutdown is only as immediate as the longest
  running task.
- The returned list is exactly the set of futures that were cancelled — the boundary case, a task
  a worker took off the queue microseconds before the drain, appears in neither the list nor the
  cancelled set, and is settled once by its worker.

### `await_termination(timeout=2.0) -> bool`
`True` when every worker thread has exited. `False` means at least one is still running a task —
**detection, not recovery**. It never hangs, and it never kills anything.

### `Future.result(timeout=None) -> T` / `Future.exception(timeout=None)`
- **Raises** the task's own exception (re-raised in the calling thread), or `CancelledError` if it
  was cancelled before starting, or `FutureTimeoutError` if the deadline passed. The timeout does
  **not** stop the work; it abandons the wait, and the task keeps running.

### `Future.cancel() -> bool`
`True` only if the task had not started. **Guarantees** the cancel-versus-start race resolves one
way or the other and the loser is told: a worker claiming an already-cancelled future drops the
task, and a `cancel()` arriving after the claim returns `False`.

### `Future.add_done_callback(cb) -> None`
Fires exactly once, **outside** the future's lock, so a callback may submit more work or inspect
the future without deadlocking. Runs immediately if the future has already settled. Exceptions
raised inside a callback are **swallowed** — deliberate, so a broken callback cannot break a
worker, and a real gap you should log around.

### Read-only views
`state`, `draining`, `stopping_now`, `queue_size`, `queue_capacity`, `pool_size`,
`active_workers`, and the `stats` counters. All snapshots of a value that moves. Never branch on
`queue_size` and then submit — that is the check-then-act race the rejection policy exists to
resolve.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a fresh thread per task

`submit` builds a `threading.Thread`, starts it, and hands back a joinable handle. Right for a
script firing off twenty downloads.

**What breaks.** A burst of 5,000 submissions creates 5,000 OS threads at ~8MB of stack each and
the box dies before any of them finish. Below that, spawning still costs more than a 200µs task.

### V2 — fixed workers over a shared queue

Start `pool_size` `Worker` threads once; `submit` pushes a `Task` and returns a `Future`. Threads
are paid for once, concurrency capped by construction.

**What breaks.** The queue is unbounded, so overload becomes an out-of-memory crash — with queue
delay outliving every caller's timeout first. And a task that raises escapes `Worker.run` and kills
that thread: the pool drops to three workers, then zero, and submissions silently stop completing.

### V3 — a bound, and the exception caught at the boundary

`Task.run` parks the exception in the future, so a bad task costs one future, not one thread. The
queue gets a capacity, forcing a question `submit` never had: what happens when it is full?

**What breaks.** A boolean cannot answer it — refuse on a request path, caller-runs for a batch
loader, evict the head for stale readings — so overflow becomes `RejectionPolicy`, and needing
`discard_oldest` and `drain` is why `BoundedTaskQueue` is not a `queue.Queue`. Shutdown is worse:
one flag either abandons queued tasks whose futures never settle, or waits on a wedged task
forever.

### V4 — two shutdowns and a future state machine

Shipped. `SHUTDOWN` drains; `STOPPING` drains the queue and cancels every abandoned future, so
blocked callers wake with `CancelledError`. Cancel-versus-start needs no queue surgery:
`set_running()` fails on a cancelled future, so one side wins and the loser is told which. Workers
poll `take(timeout=20ms)`, removing the poison-pill protocol.

**What it costs.** 20ms of shutdown latency, `pool_size` idle threads, and one promise refused —
`shutdown_now` cannot stop running work, so `await_termination` returns `False` rather than lying.
The queue stays FIFO; a priority heap would fix the urgent-task-behind-a-burst case and buy
starvation instead.

## Design patterns

**Future/Promise** is the interface between the two sides. The worker owns the producing half
(`set_running`, `set_result`, `set_exception`) and the caller owns the consuming half (`result`,
`exception`, `add_done_callback`); one `Condition` mediates. The state machine matters as much as
the value: `set_running` returning `False` is how a worker discovers the task was cancelled while
it sat in the queue, and it is why cancellation does not need to reach into the queue.

**Strategy** is `RejectionPolicy`. Four implementations, each handed the task and the executor, and
each with a completely different failure story: abort raises, caller-runs executes inline,
discard-oldest evicts the head and retries, discard drops. That the policy receives the executor —
rather than the queue — is what lets `DiscardOldestPolicy` re-enter `try_enqueue` and keep the
stats coherent. The demo runs the same overflow through three of them and shows three different
outcomes for the same submission.

**Command** is `Task`: callable, arguments and future bundled into one object with a `run()` that
never lets an exception escape. Because `run()` is self-contained, `CallerRunsPolicy` is a one-line
implementation — the same object executes correctly in a worker thread or in the caller's — and
that is the payoff for making the task a first-class object rather than a tuple.

**Producer-consumer over a bounded buffer** is the underlying concurrency pattern.
`BoundedTaskQueue` is a deque with one condition variable, and both `offer` and `take` use
`wait_for` with a predicate, which is the form that is immune to spurious wakeups and to the lost
wakeup that a plain `wait`/`notify` pair invites.

## Key decisions and trade-offs

I chose a bounded queue with an explicit rejection policy over an unbounded queue. An unbounded
queue looks kinder — nothing is ever refused — and it is the standard way to convert a latency
problem into a crash: memory grows, queue delay grows past any useful timeout, and every queued
task is work whose result nobody wants any more. A bound forces the operator to answer "what
happens under overload?" at configuration time rather than during an incident. The cost is that
the answer can be wrong, which is why it is an interface with four implementations rather than a
boolean.

I chose to write `BoundedTaskQueue` rather than wrap `queue.Queue`. This is the kind of decision
worth defending precisely: `Queue` gives you a bounded blocking FIFO and nothing else, and two of
the operations this pool needs — pop the head to make room for a newer item, and atomically empty
the queue during an immediate shutdown — cannot be expressed through its API without reaching into
its internals. A deque plus one condition is thirty lines and gives both. If neither operation were
required, wrapping the standard queue would be the right call.

I chose to capture exceptions in the future rather than let them propagate out of the worker. The
alternative kills the worker thread, and a pool that silently loses threads is the worst kind of
production failure because it degrades rather than breaks. The trade is that a task whose future
nobody inspects fails silently — `stats.failed` exists precisely so that failure is still visible,
and a production pool would also log at the boundary.

I chose to make cancellation honest: only a task that has not started can be cancelled, and
`shutdown_now` says explicitly that running tasks finish. Python has no safe thread interruption —
`ctypes`-based async exceptions can corrupt interpreter state and are the standard bad answer to
this question. The alternative is cooperative cancellation, where tasks poll a token, which works
and pushes a real burden onto every task author. I would add the token as an optional first
argument for long-running tasks and leave short ones alone.

I chose eager worker startup and a fixed pool size over lazy creation with core and maximum sizes.
It makes `submit` almost lock-free, makes the concurrency bound trivially provable — the demo
asserts peak concurrency never exceeded `pool_size` — and removes an entire class of race around
"is a worker starting or has it exited?". The cost is `pool_size` threads sitting idle in a quiet
process, which for a handful of threads is noise, and the reason real pools grow and shrink is
that they run with hundreds.

I chose to make workers daemon threads with a polling `take(timeout)` rather than blocking forever
on the queue. Polling every 20ms costs almost nothing and means a worker always notices a state
change even if it was parked when the state flipped — no shutdown sentinel objects to push, no
counting of how many poison pills to send for a pool whose size can change. The cost is a
worst-case 20ms extra latency on shutdown, which is a fine price for removing the sentinel protocol
entirely.

## Concurrency and failure modes

There are three pieces of shared mutable state and each has its own guard. The queue's deque is
guarded by its condition, with `wait_for` predicates on both ends so a full queue blocks producers
and an empty one blocks consumers without either spinning. Each future's state, value and callback
list are guarded by that future's own condition — per-future, not global, because a caller blocked
in `result()` must not delay an unrelated task's completion. The executor's lifecycle state and
stats counters are guarded by one small lock that is never held while running user code.

The subtle rule is that callbacks fire outside the future's lock. A callback that submits more work
to the same pool, or that inspects the future it was given, would otherwise re-enter a lock the
current thread already holds. The list is swapped out under the lock and drained after release,
which also guarantees each callback runs exactly once even if two threads settle the future
concurrently — `_finish` returns early for an already-settled future, so the pool's "a future
settles once" invariant holds without a compare-and-swap.

The race worth naming is cancel-versus-start. A caller cancels while a worker is picking the same
task up. `Task.run` calls `future.set_running()` first, which fails if the future is already
cancelled, so the task is dropped; if the worker wins, `cancel()` sees a non-pending state and
returns `False`. Both orders are correct and the loser is told which happened.

What still breaks. A task that blocks forever occupies a worker forever; with `pool_size` such
tasks the pool is dead and `await_termination` returns `False` rather than hanging, which is
detection, not recovery — real pools need per-task timeouts enforced by the caller. `shutdown_now`
cannot stop running work, so an immediate shutdown is only as immediate as the longest running
task. `CallerRunsPolicy` inverts the usual guarantee that `submit` is quick, and if the caller is a
single-threaded event loop it stalls everything, which is the trap in the most-recommended policy.
Exceptions inside completion callbacks are swallowed, so a broken callback is invisible; that is
deliberate — a callback must not be able to break the worker — but it needs a log line in
production. And there is no fairness: `BoundedTaskQueue` is FIFO, so a burst of cheap tasks queued
ahead of an urgent one delays it, which is what a priority queue would fix at the cost of
starvation.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** `shutdown_now()` fired while three tasks sit queued and four workers are
> mid-task. Every queued future must settle as cancelled — a caller blocked in `result()` on
> abandoned work must be woken with `CancelledError`, not left hanging — while the four running
> tasks are allowed to finish and settle normally. The task a worker claimed microseconds before
> the drain belongs to neither set and must be settled exactly once.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Workers pull from a shared queue and `submit` returns a future that eventually holds the result.
- The queue has a capacity and the pool has a fixed thread count, rather than a thread per task.

### Senior — expected
- A task that raises is caught at the worker boundary and stored in the future; the worker survives
  and the pool never silently shrinks.
- Drain and cancel are two distinct operations with two distinct promises, and `shutdown_now`
  cancels queued futures so nobody blocks forever on work that will not run.
- Cancel-versus-start is resolved by the future's state machine — `set_running` failing is how the
  worker learns the task was cancelled while queued — not by reaching into the queue.
- Callbacks fire outside the future's lock, so a callback that submits more work does not deadlock
  against the lock its own completion just released.

### Staff — differentiators
- Says out loud that `shutdown_now` cannot stop running work in Python, and refuses the
  `ctypes` async-exception answer rather than reaching for it.
- Names the FIFO queue as a fairness decision: a burst of cheap tasks delays an urgent one, and a
  priority heap trades that delay for starvation at the bottom class.
- Notices that a task blocking on a future from the same pool is thread-pool deadlock, and that
  `pool_size` such tasks wedge the pool with no counter that makes it obvious.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×1 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Letting the task's exception escape the worker loop. The pool quietly loses a thread per failure
until it has none, and nothing in the logs says so.

An unbounded queue. It is the default in most convenience APIs, it never rejects, and it turns
overload into an out-of-memory kill with a queue full of requests whose clients gave up long ago.

Blocking forever in `result()`. Any wait without a timeout is a deadlock you have not met yet.

Claiming you can cancel a running task. In Python you cannot, and saying so — then offering
cooperative cancellation — is the answer that reads as experienced.

Signalling shutdown with poison pills alone. It works until the pool size changes or a worker dies,
at which point you are counting sentinels; a state flag plus a bounded poll is simpler and cannot
under-deliver.

Calling completion callbacks while holding the future's lock. The first callback that touches the
pool deadlocks, usually in production, usually under load.

Sharing one lock for the queue, the futures and the stats. It works and it serialises everything
the pool exists to parallelise.

Creating a thread per submission "because it is simpler". That is not a pool, and the failure mode
under a traffic spike is thousands of threads, each with a stack, all context-switching.

## Follow-up questions

1. **How would you add task priorities?** Replace the deque with a heap keyed on
   `(priority, sequence)` — the sequence number keeps FIFO order within a priority and makes the
   ordering total. Then add an ageing term, because a strict priority queue starves the bottom
   class under sustained load.
2. **How would you make the pool grow and shrink with load?** Core threads that live forever plus
   overflow threads with an idle timeout, created only when the queue is full and the pool is below
   its maximum. The ordering matters: real pools queue before growing, which surprises people who
   expect a new thread per burst.
3. **How do you implement a timeout per task?** Not by interrupting the worker. Either the task
   cooperates by checking a deadline, or the caller uses `result(timeout)` and treats the value as
   abandoned — the work still runs to completion, which must be safe or must be made safe.
4. **What if a task submits another task to the same pool and waits on it?** That is thread-pool
   deadlock: with `pool_size` such tasks, every worker is blocked waiting for work that can never be
   scheduled. Rule: never block on a future from inside a pool task, or use a separate pool for the
   nested stage.
5. **How would you implement `map` so results come back in completion order?** Add a completion
   queue that each future pushes to via `add_done_callback`, and yield from it. That is the
   `as_completed` primitive, and the callback mechanism already in `Future` is exactly what it needs.
6. **Which rejection policy would you actually choose?** Caller-runs for internal batch pipelines
   where the producer can afford to slow down; abort for request-serving pools where a fast 503 is
   better than a slow anything; discard-oldest only for streams of samples where the newest value
   supersedes the old.
7. **How do you size the pool?** For CPU-bound work, cores plus one. For I/O-bound work, cores
   divided by one minus the blocking fraction — which really means: measure the wait time, then set
   it, then watch the peak queue depth counter to see whether the queue is absorbing bursts or
   permanently full.
8. **What breaks under the GIL?** CPU-bound Python tasks do not parallelise, so this pool buys
   nothing for them beyond bounded concurrency; the pool is for I/O-bound work and for calls into C
   extensions that release the GIL. For CPU work the same design compiles down to a process pool,
   where the only change is that tasks and results must be picklable.

## Complexity

Let `W` be the pool size, `Q` the queue capacity and `N` the number of tasks.

`submit` is O(1): one lock acquisition for the state check, one condition acquisition for the
enqueue, and an append. `BoundedTaskQueue.take`, `offer` and `discard_oldest` are all O(1) on a
deque. `drain` is O(Q).

`Future.result` is O(1) plus the wait. `_finish` is O(callbacks) and runs them outside the lock.
`wait_all` is O(N) waits against one shared deadline.

`shutdown` is O(W) joins plus however long the drain takes, which is O(N/W) task durations.
`shutdown_now` is O(Q) to cancel plus O(W) joins, bounded by the longest running task.

Space is O(Q) for queued tasks, O(N) for outstanding futures the caller still holds, and O(W)
thread stacks — which are the real memory cost and the reason the pool is fixed-size.

## Run it

```bash
python3 problems/thread-pool/solution.py
```

The demo maps six tasks across three workers and collects the results; makes a task raise and shows
the exception captured in the future, re-raised on `result()`, with the worker still alive; fires a
completion callback and registers a second one after the fact; times out on a blocked task and then
releases it; refuses work after shutdown; then drives the identical overflow through three
rejection policies — abort raises, caller-runs executes the task on `MainThread`, discard-oldest
cancels the stalest queued future; drains a queue with a graceful shutdown and cancels five queued
tasks with an immediate one; and finishes with two hundred tasks on four workers, asserting that
peak concurrency never exceeded four, that the shared counter reached exactly two hundred, and that
every worker thread exited. Total runtime is well under a second.
