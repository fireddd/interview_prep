"""
=============================================================================
Day 78 — Thread Pool / Executor (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Uber, Amazon, Google, and HFT firms (Jane Street,
Optiver, Citadel Securities) — usually phrased "build your own ThreadPool /
Executor; do NOT use concurrent.futures".

This is a 90-minute concurrency machine-coding round: locking and multi-
threading ARE the problem, not an afterthought. Marks are for correctness under
contention, zero data races, no deadlock, clean shutdown (no leaked threads),
and a Future abstraction that composes.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build a fixed-size thread pool from scratch. N worker threads pull tasks off a
shared, thread-safe queue and run them. submit(fn, *args) hands work to the pool
and immediately returns a Future the caller can block on for the result or the
exception. The pool shuts down cleanly: shutdown(wait=True) drains everything
already queued and then stops the workers; shutdown(wait=False) stops promptly
without draining the backlog. A task that raises must NOT kill its worker — the
exception is captured into the Future and the worker moves on.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. ThreadPool(num_workers): spawns exactly num_workers daemon-free worker
   threads that live until shutdown.
2. submit(fn, *args, **kwargs) -> Future. Enqueues the call and returns a
   Future immediately (non-blocking on the caller).
3. Future.result(timeout=None): blocks until the task finishes, then returns
   the value or RE-RAISES the captured exception. exception(timeout=None):
   blocks and returns the exception object (or None on success). done():
   non-blocking status check.
4. A worker that catches an exception from a task stores it in the Future and
   keeps pulling tasks — one bad task never removes a worker from the pool.
5. shutdown(wait=True): stop accepting new work, let queued tasks finish, then
   join all workers. shutdown(wait=False): stop accepting new work, discard the
   pending backlog, and stop workers as soon as they finish their current task.
6. submit() after shutdown raises RuntimeError.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS (the heart of the problem)
-----------------------------------------------------------------------------
What is shared, its invariant, and the primitive guarding it:

- The task queue (list of work items). INVARIANT: each submitted task is handed
  to exactly one worker and runs exactly once; no task is lost, none run twice.
  GUARDED BY: a threading.Condition (_not_empty). Producers append under the
  lock and notify; workers wait on the condition and pop under the same lock.
  The Condition (not a bare Lock) lets idle workers sleep with zero busy-wait
  and wake the instant work or a shutdown signal arrives.

- Each Future's (_value, _exception, _done). INVARIANT: written exactly once by
  the single worker that runs the task, before _done is set; readers see a
  fully-populated result the moment done() is true. GUARDED BY: a
  threading.Event per Future (_finished). The worker fills value/exception then
  calls set(); result() blocks on wait(). The Event gives a race-free, one-shot
  hand-off from producer-of-result to any number of waiters.

- _shutdown flag + _drain policy. INVARIANT: once shut down, no new task is
  accepted, and workers observe termination and exit. GUARDED BY: the same
  _not_empty Condition lock, so the shutdown decision and the queue state are
  read/written atomically together (no "checked shutdown, then queue changed"
  window). Shutdown is signalled by enqueuing one poison-pill sentinel per
  worker (wait=True: appended AFTER the backlog so they drain first; wait=False:
  the backlog is cleared and pills go to the front).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library `threading` only.
- Do NOT use concurrent.futures / ThreadPoolExecutor / queue.Queue's higher-
  level executor — build the queue coordination yourself (queue.Queue is itself
  off-limits here so the locking is visible; we hand-roll it with Condition).
- Deterministic under `python3 file.py`: assert only on FINAL invariants after
  joining every thread. No correctness depends on sleep durations.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- Does shutdown(wait=True) run tasks submitted AFTER the shutdown call? (No —
  shutdown stops acceptance; only the already-queued backlog is drained.)
- If a task raises, does the pool crash or just that Future? (Just the Future;
  the worker survives.)
- Should result() re-raise or return the exception? (result() re-raises;
  exception() returns it — mirrors concurrent.futures semantics.)
- Is fairness across tasks required? (No — FIFO best-effort; any single-run,
  no-loss ordering is acceptable.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: many producers/tasks, every task runs exactly
  once, all results/exceptions correct.
- No data races: shared queue and Future state each guarded; no field read
  without its lock/Event.
- No deadlock: Condition wait loops re-check predicates; shutdown always wakes
  every worker (one pill each).
- Clean shutdown: after shutdown(wait=True).join, NO worker thread is alive.
- Class design: ThreadPool, Future, worker loop each single-responsibility.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Future       — one-shot result cell; Event-backed blocking get, re-raises.
  _Task        — (fn, args, kwargs, future) work item.
  _POISON      — sentinel telling a worker to exit.
  ThreadPool   — owns the queue + Condition, workers, shutdown protocol.

Synchronization strategy & why:
  Condition over the queue     — one lock protects both "is there work?" and
                                 "are we shutting down?", so a worker's decision
                                 is atomic; notify_all wakes sleepers on submit
                                 or shutdown with no polling.
  Event per Future             — race-free single-writer/many-reader handoff of
                                 a result; wait(timeout) gives blocking get.
  Poison-pill shutdown         — N sentinels (one per worker) guarantee every
                                 worker is woken and exits; placing them after
                                 vs. before the backlog encodes drain vs. drop.

TIME BUDGET (90 min):
  10 read/clarify + design (queue model, Future, shutdown protocol)
  20 Future (Event-backed result/exception/re-raise)
  25 ThreadPool queue + Condition + worker loop (exception capture)
  20 shutdown(wait=True/False) via poison pills, join
  15 main() with many producers/tasks + invariant asserts + map() extension
=============================================================================
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, List, Optional


# --- Future: one-shot, Event-backed result cell -----------------------------

class Future:
    """The result handle for one submitted task.

    Single-writer (the worker running the task), many-reader (anyone calling
    result/exception). The Event makes the handoff race-free without a lock on
    the read path.
    """

    def __init__(self) -> None:
        # _value/_exception: written exactly once by the running worker BEFORE
        # _finished is set. INVARIANT: if _finished.is_set(), exactly one of
        # them is meaningful and safe to read. GUARDED BY: _finished (Event).
        self._value: Any = None
        self._exception: Optional[BaseException] = None
        self._finished = threading.Event()

    # -- called by the worker (producer of the result) ----------------------

    def _set_result(self, value: Any) -> None:
        self._value = value
        self._finished.set()  # publish: happens-after the write above

    def _set_exception(self, exc: BaseException) -> None:
        self._exception = exc
        self._finished.set()

    # -- called by consumers -------------------------------------------------

    def done(self) -> bool:
        return self._finished.is_set()

    def result(self, timeout: Optional[float] = None) -> Any:
        """Block until finished; return value or RE-RAISE the exception."""
        if not self._finished.wait(timeout):
            raise TimeoutError("Future result not ready within timeout")
        if self._exception is not None:
            raise self._exception
        return self._value

    def exception(self, timeout: Optional[float] = None) -> Optional[BaseException]:
        """Block until finished; return the exception object (None on success)."""
        if not self._finished.wait(timeout):
            raise TimeoutError("Future not finished within timeout")
        return self._exception


# --- Work item + shutdown sentinel ------------------------------------------

class _Task:
    __slots__ = ("fn", "args", "kwargs", "future")

    def __init__(self, fn: Callable, args: tuple, kwargs: dict, future: Future):
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.future = future


_POISON = object()  # sentinel work item: tells the receiving worker to exit


# --- ThreadPool -------------------------------------------------------------

class ThreadPool:
    def __init__(self, num_workers: int) -> None:
        if num_workers <= 0:
            raise ValueError("num_workers must be positive")
        self._num_workers = num_workers

        # _queue: FIFO of _Task | _POISON. INVARIANT: every appended task is
        # popped by exactly one worker and executed exactly once. GUARDED BY:
        # _cond (its lock protects queue + _shutdown together).
        self._queue: List[Any] = []

        # _shutdown: once True, submit() is rejected. INVARIANT: read/written
        # only while holding _cond so shutdown state and queue mutate atomically.
        self._shutdown = False

        self._cond = threading.Condition()

        self._workers: List[threading.Thread] = []
        for i in range(num_workers):
            t = threading.Thread(target=self._worker_loop, name=f"worker-{i}")
            t.start()
            self._workers.append(t)

    # -- public API ----------------------------------------------------------

    def submit(self, fn: Callable, *args: Any, **kwargs: Any) -> Future:
        future = Future()
        task = _Task(fn, args, kwargs, future)
        with self._cond:
            if self._shutdown:
                raise RuntimeError("cannot submit to a shut-down ThreadPool")
            self._queue.append(task)
            self._cond.notify()  # wake one idle worker; work is available
        return future

    def map(self, fn: Callable, iterable) -> List[Any]:
        """Live extension: submit fn over every item, return results in order.

        Built purely on submit()+result(); the engine is unchanged. Re-raises
        the first task's exception when its result is collected.
        """
        futures = [self.submit(fn, item) for item in iterable]
        return [f.result() for f in futures]

    def shutdown(self, wait: bool = True) -> None:
        """Stop accepting work and stop the workers.

        wait=True : drain the queued backlog first, then exit each worker.
        wait=False: drop the backlog, exit workers after their current task.
        """
        with self._cond:
            if self._shutdown:
                return
            self._shutdown = True
            if not wait:
                self._queue.clear()  # drop pending backlog
            # One poison pill per worker guarantees each worker wakes and exits.
            # Appending AFTER the (possibly drained) backlog means every real
            # task queued before shutdown is processed first when wait=True.
            for _ in range(self._num_workers):
                self._queue.append(_POISON)
            self._cond.notify_all()  # wake every sleeping worker

        # Join OUTSIDE the lock: workers need the lock to pop their pill.
        for t in self._workers:
            t.join()

    # -- worker loop ---------------------------------------------------------

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                # Sleep until there is a queue item (task or poison). The while
                # loop re-checks the predicate on every wake (spurious or real),
                # which is why this is correct without polling.
                while not self._queue:
                    self._cond.wait()
                item = self._queue.pop(0)  # FIFO
            if item is _POISON:
                return  # exit thread; my pill was consumed exactly once
            self._run(item)

    @staticmethod
    def _run(task: _Task) -> None:
        """Run one task; capture ANY exception into its Future so the worker
        survives and keeps pulling work (requirement 4)."""
        try:
            result = task.fn(*task.args, **task.kwargs)
        except BaseException as exc:  # noqa: BLE001 — deliberate: never die
            task.future._set_exception(exc)
        else:
            task.future._set_result(result)


# --- Demo -------------------------------------------------------------------

def main() -> None:
    # Shared, lock-guarded counters let us assert FINAL invariants that hold
    # regardless of how the OS scheduled the threads.
    run_count = 0
    run_lock = threading.Lock()

    def square(n: int) -> int:
        nonlocal run_count
        time.sleep(0.001)  # simulate a little work; correctness never depends on it
        with run_lock:  # INVARIANT scaffolding: count every execution exactly once
            run_count += 1
        return n * n

    def boom(n: int) -> int:
        nonlocal run_count
        with run_lock:
            run_count += 1
        raise ValueError(f"task {n} exploded")

    # ---- Many tasks, some raising, collected via futures ----------------
    pool = ThreadPool(num_workers=4)
    N = 200
    ok_futures = [pool.submit(square, i) for i in range(N)]
    bad_futures = [pool.submit(boom, i) for i in range(10)]

    # Results correct
    for i, f in enumerate(ok_futures):
        assert f.result() == i * i, f"wrong result for {i}"

    # Exceptions captured, worker survived each one
    for i, f in enumerate(bad_futures):
        exc = f.exception()
        assert isinstance(exc, ValueError), f"expected ValueError, got {exc!r}"
        try:
            f.result()
            assert False, "result() should have re-raised"
        except ValueError:
            pass
    print("[ok] results correct + exceptions captured; workers survived raises")

    # INVARIANT: every submitted task ran EXACTLY once (no loss, no double-run)
    assert run_count == N + 10, f"expected {N + 10} runs, got {run_count}"
    print(f"[ok] all {N + 10} tasks ran exactly once")

    # ---- map() live extension -------------------------------------------
    squares = pool.map(square, range(20))
    assert squares == [i * i for i in range(20)], "map() results wrong/misordered"
    print("[ok] map() extension returns ordered results")

    # ---- Graceful shutdown drains the backlog ----------------------------
    drain_pool = ThreadPool(num_workers=3)
    tail_futures = [drain_pool.submit(square, i) for i in range(50)]
    drain_pool.shutdown(wait=True)  # must finish all 50 before stopping
    for i, f in enumerate(tail_futures):
        assert f.done(), f"task {i} was not drained before shutdown"
        assert f.result() == i * i
    # INVARIANT: clean shutdown — no worker thread left alive
    assert all(not t.is_alive() for t in drain_pool._workers), "leaked worker(s)"
    print("[ok] shutdown(wait=True) drained backlog; no threads leaked")

    # ---- submit() after shutdown is rejected -----------------------------
    try:
        drain_pool.submit(square, 1)
        assert False, "submit after shutdown must raise"
    except RuntimeError:
        pass
    print("[ok] submit after shutdown rejected")

    # ---- shutdown(wait=False) stops promptly, still no leaks --------------
    prompt_pool = ThreadPool(num_workers=3)
    for i in range(100):
        prompt_pool.submit(square, i)
    prompt_pool.shutdown(wait=False)  # drop backlog, stop soon
    assert all(not t.is_alive() for t in prompt_pool._workers), "leaked worker(s)"
    print("[ok] shutdown(wait=False) stopped promptly; no threads leaked")

    # Clean up the first pool too so nothing is left running.
    pool.shutdown(wait=True)
    assert all(not t.is_alive() for t in pool._workers)

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Two hand-offs, two primitives. The task queue is many-writer/many-reader:
#   guard it with a Condition so "is there work OR are we shutting down?" is one
#   atomic decision and idle workers sleep (no busy-wait). Each Future is
#   single-writer/many-reader: an Event gives a race-free, one-shot publish of
#   the result that any number of result() callers can block on.
# - Poison pills make shutdown deterministic: exactly one sentinel per worker
#   guarantees every worker wakes and exits once. Placing pills AFTER the backlog
#   drains it (wait=True); clearing the backlog first drops it (wait=False).
# - A worker must be exception-proof. Catch BaseException around the task, stash
#   it in the Future, and loop — one bad task can never shrink the pool.
# - Test the INVARIANTS, not the schedule: a lock-guarded run counter proves
#   "every task ran exactly once," and is_alive() over the workers proves "clean
#   shutdown, no leaks." Both hold under any thread interleaving, so the test is
#   green every run — never assert that a race happened or sleep for correctness.
# - The wait loop `while not self._queue: cond.wait()` re-checks the predicate on
#   every wake, which is what makes it immune to spurious wakeups and to the
#   check-then-act race that a bare Lock + flag would suffer.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: ThreadPoolExecutor — the stdlib pool whose worker/task-
#   queue design you're rebuilding —
#   https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor
# - Python docs: queue module — the thread-safe task queue workers pull from
#   —
#   https://docs.python.org/3/library/queue.html
# - Python docs: Thread objects — starting, joining and cleanly draining
#   worker threads —
#   https://docs.python.org/3/library/threading.html#thread-objects
# =============================================================================
