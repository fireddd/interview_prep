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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
