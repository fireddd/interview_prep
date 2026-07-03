"""
Machine Coding Exercise — Day 78: Thread Pool / Executor
Time limit: 90 minutes

Asked (in various forms) at: Uber, Amazon, Google, and HFT firms (Jane Street,
Optiver, Citadel Securities). Usual phrasing: "build your own thread pool; do
NOT use concurrent.futures."

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a fixed-size thread pool from scratch. N worker threads pull tasks off a
shared, thread-safe queue and run them. submit(fn, *args) enqueues work and
returns a Future immediately. shutdown drains-then-stops or stops-promptly. A
task that raises must not kill its worker — capture the exception in the Future.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. ThreadPool(num_workers) spawns exactly num_workers worker threads.
2. submit(fn, *args, **kwargs) -> Future, non-blocking on the caller.
3. Future.result(timeout=None) blocks then returns the value or RE-RAISES the
   captured exception; exception(timeout=None) returns the exception (or None);
   done() is a non-blocking status check.
4. A worker survives a task that raises — the exception goes into the Future and
   the worker keeps pulling tasks.
5. shutdown(wait=True) drains the queued backlog then joins all workers;
   shutdown(wait=False) drops the backlog and stops workers promptly.
6. submit() after shutdown raises RuntimeError.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- The task queue is shared by all producers and all workers. INVARIANT: each
  submitted task runs EXACTLY once — none lost, none run twice. Guard the queue
  (and the shutdown flag, read together) with a threading.Condition; workers
  wait() on it and are notified on submit and on shutdown. No busy-waiting.
- Each Future's result/exception is written once by the running worker, then
  published. Use a threading.Event per Future for a race-free hand-off; readers
  block on wait().
- Shutdown must wake and terminate every worker: enqueue one poison-pill
  sentinel per worker (after the backlog to drain, or after clearing it to drop).

-----------------------------------------------------------------------------
EXTENSION (after the core works)
-----------------------------------------------------------------------------
Add map(fn, iterable) built purely on submit()+result(), returning results in
input order — no engine changes.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (every task runs exactly once) | no data races
(queue + Future each guarded) | no deadlock (wait loops re-check predicates;
shutdown wakes all) | clean shutdown (no worker alive after join) | class design
(ThreadPool / Future / worker loop each one concern).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why use a threading.Condition for the task queue instead of a plain Lock
    plus a boolean "has_work" flag?
Q2. Why is each Future backed by an Event rather than protected by the pool's
    queue lock?
Q3. How do poison pills guarantee EVERY worker exits on shutdown, and how does
    pill placement encode wait=True vs wait=False?
Q4. Why must the worker catch BaseException around a task, and what breaks if it
    doesn't?
Q5. Why is the worker's dequeue written as `while not self._queue:
    cond.wait()` (a loop) instead of a single `if`?

--- ANSWERS ---
A1. A Condition lets an idle worker sleep and be woken the instant work OR a
    shutdown signal arrives, with the queue state and shutdown flag read
    atomically under one lock — no busy-wait and no check-then-act race. A bare
    Lock+flag forces polling or races between "saw no work" and "work arrived."
A2. The Future is a single-writer/many-reader hand-off independent of the queue;
    an Event gives a race-free one-shot publish (write value, then set()) that
    any number of result() waiters can block on, without contending on or
    coupling to the pool's queue lock.
A3. Exactly one pill per worker means every worker dequeues exactly one pill and
    returns. Appending pills AFTER the existing backlog drains it first
    (wait=True); clearing the backlog then appending pills drops pending work
    (wait=False). notify_all wakes every sleeping worker.
A4. So one failing task can never remove a worker from the pool. Without the
    catch, an uncaught exception unwinds the worker's run loop, the thread dies,
    the pool silently shrinks, and its Future never completes (result() hangs).
A5. wait() can return on a spurious wakeup or after another worker already took
    the item; the loop re-checks the predicate so we only proceed when the queue
    truly has an item — immune to spurious and lost wakeups.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, List, Optional


class Future:
    def __init__(self) -> None:
        # TODO(you): value, exception, and an Event to publish completion
        raise NotImplementedError

    def done(self) -> bool:
        raise NotImplementedError

    def result(self, timeout: Optional[float] = None) -> Any:
        # TODO(you): block on the Event; return value or RE-RAISE exception
        raise NotImplementedError

    def exception(self, timeout: Optional[float] = None) -> Optional[BaseException]:
        raise NotImplementedError


class ThreadPool:
    def __init__(self, num_workers: int) -> None:
        # TODO(you): queue, Condition, shutdown flag, spawn workers
        raise NotImplementedError

    def submit(self, fn: Callable, *args: Any, **kwargs: Any) -> Future:
        # TODO(you): reject if shut down; enqueue task + notify; return Future
        raise NotImplementedError

    def shutdown(self, wait: bool = True) -> None:
        # TODO(you): set flag, (drain or drop), poison-pill each worker, join
        raise NotImplementedError

    def _worker_loop(self) -> None:
        # TODO(you): wait for an item; exit on poison; else run + capture
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefFuture:
    def __init__(self) -> None:
        self._value: Any = None
        self._exc: Optional[BaseException] = None
        self._finished = threading.Event()

    def _set_result(self, value: Any) -> None:
        self._value = value
        self._finished.set()

    def _set_exception(self, exc: BaseException) -> None:
        self._exc = exc
        self._finished.set()

    def done(self) -> bool:
        return self._finished.is_set()

    def result(self, timeout: Optional[float] = None) -> Any:
        if not self._finished.wait(timeout):
            raise TimeoutError("result not ready")
        if self._exc is not None:
            raise self._exc
        return self._value

    def exception(self, timeout: Optional[float] = None) -> Optional[BaseException]:
        if not self._finished.wait(timeout):
            raise TimeoutError("not finished")
        return self._exc


class _RefTask:
    __slots__ = ("fn", "args", "kwargs", "future")

    def __init__(self, fn, args, kwargs, future):
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.future = future


_POISON = object()


class _RefThreadPool:
    def __init__(self, num_workers: int) -> None:
        if num_workers <= 0:
            raise ValueError("num_workers must be positive")
        self._n = num_workers
        self._queue: List[Any] = []       # guarded by _cond
        self._shutdown = False            # guarded by _cond
        self._cond = threading.Condition()
        self._workers: List[threading.Thread] = []
        for i in range(num_workers):
            t = threading.Thread(target=self._worker_loop, name=f"w{i}")
            t.start()
            self._workers.append(t)

    def submit(self, fn, *args, **kwargs) -> _RefFuture:
        fut = _RefFuture()
        task = _RefTask(fn, args, kwargs, fut)
        with self._cond:
            if self._shutdown:
                raise RuntimeError("pool is shut down")
            self._queue.append(task)
            self._cond.notify()
        return fut

    def map(self, fn, iterable) -> List[Any]:
        futures = [self.submit(fn, x) for x in iterable]
        return [f.result() for f in futures]

    def shutdown(self, wait: bool = True) -> None:
        with self._cond:
            if self._shutdown:
                return
            self._shutdown = True
            if not wait:
                self._queue.clear()
            for _ in range(self._n):
                self._queue.append(_POISON)
            self._cond.notify_all()
        for t in self._workers:
            t.join()

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue:
                    self._cond.wait()
                item = self._queue.pop(0)
            if item is _POISON:
                return
            try:
                res = item.fn(*item.args, **item.kwargs)
            except BaseException as exc:  # never let a task kill the worker
                item.future._set_exception(exc)
            else:
                item.future._set_result(res)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    run_count = 0
    run_lock = threading.Lock()

    def square(n):
        nonlocal run_count
        time.sleep(0.001)
        with run_lock:
            run_count += 1
        return n * n

    def boom(n):
        nonlocal run_count
        with run_lock:
            run_count += 1
        raise ValueError(f"boom {n}")

    pool = _RefThreadPool(4)
    N = 150
    ok = [pool.submit(square, i) for i in range(N)]
    bad = [pool.submit(boom, i) for i in range(8)]

    for i, f in enumerate(ok):
        assert f.result() == i * i

    for f in bad:
        assert isinstance(f.exception(), ValueError)
        try:
            f.result()
            assert False, "result() must re-raise"
        except ValueError:
            pass

    # INVARIANT: every task ran exactly once
    assert run_count == N + 8, f"expected {N + 8}, got {run_count}"

    # map() extension, ordered results
    assert pool.map(square, range(15)) == [i * i for i in range(15)]

    # graceful drain then clean shutdown
    drain = _RefThreadPool(3)
    tail = [drain.submit(square, i) for i in range(40)]
    drain.shutdown(wait=True)
    for i, f in enumerate(tail):
        assert f.done() and f.result() == i * i
    assert all(not t.is_alive() for t in drain._workers), "leaked worker"

    # submit after shutdown rejected
    try:
        drain.submit(square, 1)
        assert False
    except RuntimeError:
        pass

    # prompt shutdown, no leaks
    prompt = _RefThreadPool(3)
    for i in range(60):
        prompt.submit(square, i)
    prompt.shutdown(wait=False)
    assert all(not t.is_alive() for t in prompt._workers), "leaked worker"

    pool.shutdown(wait=True)
    assert all(not t.is_alive() for t in pool._workers)


if __name__ == "__main__":
    tests()
    print("All tests passed.")
