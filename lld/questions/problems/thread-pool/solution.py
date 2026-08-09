"""Thread Pool Executor — real worker threads over a bounded queue, with futures.

Central abstraction: `ThreadPoolExecutor.submit(fn, *args) -> Future`. Work is wrapped in a
`Task`, offered to a `BoundedTaskQueue`, and picked up by `Worker` threads that run it and push
the outcome — value or exception — into the caller's `Future`. When the queue is full a
`RejectionPolicy` decides what happens, which is the difference between backpressure and a
silently unbounded memory leak.

Patterns: Producer-consumer over a bounded queue, Strategy (rejection policies), Future/Promise,
Command (`Task`), and an explicit executor lifecycle with graceful and immediate shutdown.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Generic, Iterable, TypeVar

T = TypeVar("T")

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ExecutorError(Exception):
    """Base class for pool failures."""


class RejectedExecutionError(ExecutorError):
    """The queue was full and the rejection policy chose to refuse the task."""


class ExecutorShutdownError(ExecutorError):
    """Work was submitted after shutdown was requested."""


class CancelledError(ExecutorError):
    """The future was cancelled before it started running."""


class FutureTimeoutError(ExecutorError):
    """`Future.result` waited longer than the caller allowed."""


# ---------------------------------------------------------------------------
# Future — the handle the caller keeps
# ---------------------------------------------------------------------------


class FutureState(Enum):
    PENDING = "pending"        # queued, not yet picked up
    RUNNING = "running"        # a worker owns it; cancellation is no longer possible
    COMPLETED = "completed"    # finished with a value
    FAILED = "failed"          # finished with an exception
    CANCELLED = "cancelled"    # never ran


class Future(Generic[T]):
    """A one-shot slot for a result, an exception, or a cancellation.

    The single most important property: a task that raises does not kill its worker and does not
    print a stack trace into the void. The exception is captured here and re-raised in whichever
    thread calls `result()`, so the failure surfaces where somebody can handle it.

    Thread safety: one `Condition` guards the state, the value and the callback list. Waiters
    block on it; the worker notifies once when the outcome is set.
    """

    __slots__ = ("_cond", "_state", "_value", "_error", "_callbacks", "task_id")

    def __init__(self, task_id: str = "") -> None:
        self._cond = threading.Condition()
        self._state = FutureState.PENDING
        self._value: T | None = None
        self._error: BaseException | None = None
        self._callbacks: list[Callable[[Future[T]], None]] = []
        self.task_id = task_id

    # -- state --------------------------------------------------------------
    @property
    def state(self) -> FutureState:
        with self._cond:
            return self._state

    def done(self) -> bool:
        with self._cond:
            return self._state in (FutureState.COMPLETED, FutureState.FAILED,
                                   FutureState.CANCELLED)

    def cancelled(self) -> bool:
        return self.state is FutureState.CANCELLED

    # -- producer side (worker thread) --------------------------------------
    def set_running(self) -> bool:
        """Claim the future. Returns False if it was cancelled while queued."""
        with self._cond:
            if self._state is FutureState.CANCELLED:
                return False
            self._state = FutureState.RUNNING
            return True

    def set_result(self, value: T) -> None:
        self._finish(FutureState.COMPLETED, value=value)

    def set_exception(self, error: BaseException) -> None:
        self._finish(FutureState.FAILED, error=error)

    def cancel(self) -> bool:
        """Only a task that has not started can be cancelled. Python cannot interrupt a thread."""
        with self._cond:
            if self._state is not FutureState.PENDING:
                return False
        self._finish(FutureState.CANCELLED)
        return True

    def _finish(self, state: FutureState, value: T | None = None,
                error: BaseException | None = None) -> None:
        with self._cond:
            if self._state in (FutureState.COMPLETED, FutureState.FAILED,
                               FutureState.CANCELLED):
                return  # a future settles exactly once
            self._state = state
            self._value = value
            self._error = error
            callbacks, self._callbacks = self._callbacks, []
            self._cond.notify_all()
        # Callbacks run outside the lock: a callback that submits more work would otherwise
        # deadlock against the very lock its own completion needs.
        for callback in callbacks:
            self._safe_call(callback)

    # -- consumer side ------------------------------------------------------
    def result(self, timeout: float | None = None) -> T:
        """Block for the outcome. Re-raises the task's exception in the calling thread."""
        with self._cond:
            if not self._cond.wait_for(self._settled, timeout=timeout):
                raise FutureTimeoutError(f"future {self.task_id or '?'} not done in {timeout}s")
            if self._state is FutureState.CANCELLED:
                raise CancelledError(f"task {self.task_id or '?'} was cancelled")
            if self._error is not None:
                raise self._error
            return self._value  # type: ignore[return-value]

    def exception(self, timeout: float | None = None) -> BaseException | None:
        with self._cond:
            if not self._cond.wait_for(self._settled, timeout=timeout):
                raise FutureTimeoutError(f"future {self.task_id or '?'} not done in {timeout}s")
            return self._error

    def add_done_callback(self, callback: Callable[[Future[T]], None]) -> None:
        """Run now if already settled, otherwise on completion. Exceptions are swallowed."""
        with self._cond:
            if not self._settled():
                self._callbacks.append(callback)
                return
        self._safe_call(callback)

    def _settled(self) -> bool:
        return self._state in (FutureState.COMPLETED, FutureState.FAILED, FutureState.CANCELLED)

    def _safe_call(self, callback: Callable[[Future[T]], None]) -> None:
        try:
            callback(self)
        except Exception:  # a broken callback must not break the worker that ran the task
            pass

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Future {self.task_id} {self.state.value}>"


def wait_all(futures: Iterable[Future[Any]], timeout: float = 2.0) -> list[Future[Any]]:
    """Block until every future has settled, or raise. Bounded so a test cannot hang."""
    deadline = time.monotonic() + timeout
    settled = []
    for future in futures:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise FutureTimeoutError("wait_all timed out")
        future.exception(timeout=remaining)
        settled.append(future)
    return settled


# ---------------------------------------------------------------------------
# Task — the Command object the queue carries
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Task:
    """A callable, its arguments, and the future that receives the outcome."""

    task_id: str
    fn: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    future: Future[Any]
    submitted_at: float

    def run(self) -> None:
        """Execute here, in whichever thread is calling. Never lets an exception escape."""
        if not self.future.set_running():
            return  # cancelled while it sat in the queue
        try:
            self.future.set_result(self.fn(*self.args, **self.kwargs))
        except BaseException as exc:  # noqa: BLE001 - capturing is the entire point
            self.future.set_exception(exc)


# ---------------------------------------------------------------------------
# The bounded queue
# ---------------------------------------------------------------------------


class BoundedTaskQueue:
    """A blocking deque with a capacity, plus the two operations `queue.Queue` will not give you.

    `discard_oldest` needs to pop the head, and `drain` needs to empty the queue atomically for an
    immediate shutdown. Both are impossible through the standard `Queue` API, which is the honest
    reason this class exists rather than a wrapper.
    """

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("queue capacity must be positive")
        self.capacity = capacity
        self._items: deque[Task] = deque()
        self._cond = threading.Condition()
        self._closed = False

    def __len__(self) -> int:
        with self._cond:
            return len(self._items)

    def offer(self, task: Task, timeout: float = 0.0) -> bool:
        """Enqueue, waiting up to `timeout` for room. False means the queue stayed full."""
        with self._cond:
            if self._closed:
                return False
            if not self._cond.wait_for(lambda: len(self._items) < self.capacity or self._closed,
                                       timeout=timeout):
                return False
            if self._closed:
                return False
            self._items.append(task)
            self._cond.notify()
            return True

    def take(self, timeout: float) -> Task | None:
        """Block for a task. None means 'nothing arrived, go and re-check your exit condition'."""
        with self._cond:
            if not self._cond.wait_for(lambda: self._items or self._closed, timeout=timeout):
                return None
            if not self._items:
                return None
            task = self._items.popleft()
            self._cond.notify()  # a producer may be waiting for room
            return task

    def discard_oldest(self) -> Task | None:
        with self._cond:
            if not self._items:
                return None
            task = self._items.popleft()
            self._cond.notify()
            return task

    def drain(self) -> list[Task]:
        with self._cond:
            dropped = list(self._items)
            self._items.clear()
            self._cond.notify_all()
            return dropped

    def close(self) -> None:
        """Wake every waiter so workers can notice the pool is shutting down."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()


# ---------------------------------------------------------------------------
# Strategy seam — what to do when the queue is full
# ---------------------------------------------------------------------------


class RejectionPolicy(ABC):
    """Called when the queue refuses a task. The policy owns the task's fate from here."""

    @abstractmethod
    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class AbortPolicy(RejectionPolicy):
    """Raise. The caller learns immediately that the system is over capacity — the safe default."""

    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None:
        task.future.cancel()
        raise RejectedExecutionError(
            f"queue full ({executor.queue_size}/{executor.queue_capacity}); {task.task_id} refused")


class CallerRunsPolicy(RejectionPolicy):
    """Run the task in the submitting thread.

    This is backpressure with teeth: the producer is now doing the work, so it cannot submit
    anything else while it runs, and the arrival rate drops to the service rate automatically.
    The cost is latency spikes in the caller and, if the caller is an event loop, a stall.
    """

    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None:
        executor.stats.caller_ran += 1
        task.run()


class DiscardOldestPolicy(RejectionPolicy):
    """Drop the head of the queue and retry. Correct for staleness-sensitive work.

    Sensor readings, price ticks and progress updates are worth less the older they get, so
    keeping the newest item is what the domain wants. Never use it for work that must not be lost.
    """

    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None:
        victim = executor.discard_oldest()
        if victim is not None:
            victim.future.cancel()
            executor.stats.discarded += 1
        if not executor.try_enqueue(task):
            task.future.cancel()
            executor.stats.discarded += 1


class DiscardPolicy(RejectionPolicy):
    """Silently drop the new task. Cheapest, and the easiest to regret."""

    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None:
        task.future.cancel()
        executor.stats.discarded += 1


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------


class Worker(threading.Thread):
    """One pool thread. Loops on the queue until the pool tells it to stop.

    Daemon threads on purpose: a worker blocked on a task must never prevent interpreter exit.
    Correct shutdown is still explicit — `shutdown` joins every worker — but a bug in a task
    cannot wedge the process.
    """

    def __init__(self, executor: ThreadPoolExecutor, name: str, poll_interval: float) -> None:
        super().__init__(name=name, daemon=True)
        self._executor = executor
        self._poll = poll_interval
        self.completed = 0

    def run(self) -> None:
        queue = self._executor.queue
        while True:
            if self._executor.stopping_now:
                return
            task = queue.take(timeout=self._poll)
            if task is None:
                # Nothing to do. Exit only if the pool is draining and the queue really is empty.
                if self._executor.draining and len(queue) == 0:
                    return
                continue
            task.run()
            self.completed += 1
            self._executor.record_completion(task)


# ---------------------------------------------------------------------------
# The executor
# ---------------------------------------------------------------------------


class ExecutorState(Enum):
    RUNNING = "running"        # accepting work
    SHUTDOWN = "shutdown"      # no new work, finish what is queued
    STOPPING = "stopping"      # no new work, queued work abandoned
    TERMINATED = "terminated"  # every worker has exited


@dataclass(slots=True)
class PoolStats:
    submitted: int = 0
    completed: int = 0
    failed: int = 0
    rejected: int = 0
    discarded: int = 0
    caller_ran: int = 0
    peak_queue_depth: int = 0


class ThreadPoolExecutor:
    """Fixed pool of workers over a bounded queue, with futures and a rejection policy.

    The four decisions that define a pool are all explicit here: how many threads, how deep the
    queue, what happens when the queue is full, and what shutdown means. Getting any of them by
    accident is how a service ends up with an unbounded queue that turns a latency problem into an
    out-of-memory crash.

    Thread safety: the queue owns its own condition, so the executor's lock only guards lifecycle
    state and the stats counters. Workers are started eagerly, which keeps `submit` lock-free
    apart from the state check.
    """

    def __init__(
        self,
        pool_size: int = 4,
        queue_capacity: int = 16,
        rejection_policy: RejectionPolicy | None = None,
        offer_timeout: float = 0.0,
        poll_interval: float = 0.02,
        name: str = "pool",
    ) -> None:
        if pool_size <= 0:
            raise ValueError("pool_size must be positive")
        self.queue = BoundedTaskQueue(queue_capacity)
        self._policy = rejection_policy or AbortPolicy()
        self._offer_timeout = offer_timeout
        self._state = ExecutorState.RUNNING
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self.stats = PoolStats()
        self._workers = [
            Worker(self, f"{name}-worker-{i + 1}", poll_interval) for i in range(pool_size)
        ]
        for worker in self._workers:
            worker.start()

    # -- introspection ------------------------------------------------------
    @property
    def state(self) -> ExecutorState:
        with self._lock:
            return self._state

    @property
    def draining(self) -> bool:
        with self._lock:
            return self._state in (ExecutorState.SHUTDOWN, ExecutorState.STOPPING)

    @property
    def stopping_now(self) -> bool:
        with self._lock:
            return self._state is ExecutorState.STOPPING

    @property
    def queue_size(self) -> int:
        return len(self.queue)

    @property
    def queue_capacity(self) -> int:
        return self.queue.capacity

    @property
    def pool_size(self) -> int:
        return len(self._workers)

    @property
    def active_workers(self) -> int:
        return sum(1 for w in self._workers if w.is_alive())

    # -- submission ---------------------------------------------------------
    def submit(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> Future[T]:
        """Queue work and hand back a future. May raise if the rejection policy says so."""
        with self._lock:
            if self._state is not ExecutorState.RUNNING:
                raise ExecutorShutdownError(f"executor is {self._state.value}")
            task_id = f"t{next(self._ids):03d}"
            self.stats.submitted += 1
        future: Future[T] = Future(task_id)
        task = Task(task_id, fn, args, kwargs, future, time.monotonic())
        if not self.try_enqueue(task):
            try:
                self._policy.reject(task, self)
            except RejectedExecutionError:
                with self._lock:
                    self.stats.rejected += 1
                raise
        return future

    def map(self, fn: Callable[[Any], T], items: Iterable[Any]) -> list[Future[T]]:
        """Convenience over `submit`. Returns futures, not results — the caller decides to block."""
        return [self.submit(fn, item) for item in items]

    def try_enqueue(self, task: Task) -> bool:
        if self.queue.offer(task, timeout=self._offer_timeout):
            with self._lock:
                self.stats.peak_queue_depth = max(self.stats.peak_queue_depth, len(self.queue))
            return True
        return False

    def discard_oldest(self) -> Task | None:
        return self.queue.discard_oldest()

    def record_completion(self, task: Task) -> None:
        with self._lock:
            self.stats.completed += 1
            if task.future.state is FutureState.FAILED:
                self.stats.failed += 1

    # -- lifecycle ----------------------------------------------------------
    def shutdown(self, wait: bool = True, timeout: float = 2.0) -> None:
        """Graceful: refuse new work, finish everything already queued, then join."""
        with self._lock:
            if self._state is ExecutorState.RUNNING:
                self._state = ExecutorState.SHUTDOWN
        if wait:
            self.await_termination(timeout)

    def shutdown_now(self, timeout: float = 2.0) -> list[Task]:
        """Immediate: refuse new work, cancel everything queued, let running tasks finish.

        The last clause is not a design choice, it is Python: there is no safe way to interrupt a
        thread that is executing arbitrary code. Anything that claims otherwise is either polling a
        cancellation flag inside the task or lying.
        """
        with self._lock:
            self._state = ExecutorState.STOPPING
        dropped = self.queue.drain()
        for task in dropped:
            task.future.cancel()
        self.queue.close()
        self.await_termination(timeout)
        return dropped

    def await_termination(self, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        if self.draining:
            self.queue.close()  # wake workers parked on an empty queue so they can exit
        for worker in self._workers:
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
        alive = [w for w in self._workers if w.is_alive()]
        if not alive:
            with self._lock:
                self._state = ExecutorState.TERMINATED
            return True
        return False

    # -- context manager ----------------------------------------------------
    def __enter__(self) -> ThreadPoolExecutor:
        return self

    def __exit__(self, *exc: object) -> None:
        self.shutdown(wait=True)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"<ThreadPoolExecutor {self._state.value} workers={self.pool_size} "
                f"queued={self.queue_size}/{self.queue_capacity}>")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def until(predicate: Callable[[], bool], timeout: float = 1.0) -> bool:
    """Poll a condition with a deadline. Used by the demo so it never sleeps 'long enough'."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.001)
    return predicate()


def demo() -> None:
    # --- 1. the happy path: submit, get futures, collect results ----------
    print("== Submit returns a future; the worker fills it in ==")
    pool = ThreadPoolExecutor(pool_size=3, queue_capacity=8, name="demo")
    squares = pool.map(lambda n: n * n, range(6))
    wait_all(squares)
    assert [f.result() for f in squares] == [0, 1, 4, 9, 16, 25]
    assert all(f.state is FutureState.COMPLETED for f in squares)
    print(f"  6 tasks on {pool.pool_size} workers -> {[f.result() for f in squares]}")

    # --- 2. a task that raises fails its future, not its worker ------------
    print("== An exception is captured in the future and re-raised on result() ==")
    def explode(n: int) -> int:
        raise ValueError(f"cannot process {n}")

    bad = pool.submit(explode, 42)
    assert isinstance(bad.exception(timeout=1.0), ValueError)
    try:
        bad.result(timeout=1.0)
        raise AssertionError("result() must re-raise the task's exception")
    except ValueError as exc:
        print(f"  future state {bad.state.value}, result() raised: {exc}")
    assert pool.active_workers == 3, "a failing task must not kill its worker"
    good = pool.submit(lambda: "still alive")
    assert good.result(timeout=1.0) == "still alive"
    print(f"  workers still up: {pool.active_workers}/{pool.pool_size}")

    # --- 3. done callbacks -------------------------------------------------
    seen: list[str] = []
    finished = pool.submit(lambda: 7)
    finished.add_done_callback(lambda f: seen.append(f"{f.task_id}={f.result()}"))
    assert finished.result(timeout=1.0) == 7
    assert until(lambda: bool(seen)), "the callback should fire on completion"
    assert seen[0].endswith("=7"), seen
    # Registering after completion runs immediately rather than never.
    finished.add_done_callback(lambda f: seen.append("late"))
    assert seen[-1] == "late"
    print(f"  done callbacks fired: {seen}")

    # --- 4. blocking with a timeout ---------------------------------------
    gate = threading.Event()
    blocked = pool.submit(gate.wait, 1.0)
    try:
        blocked.result(timeout=0.05)
        raise AssertionError("a blocked task must time out")
    except FutureTimeoutError as exc:
        print(f"  FutureTimeoutError: {exc}")
    gate.set()
    assert blocked.result(timeout=1.0) is True
    pool.shutdown(wait=True)
    assert pool.state is ExecutorState.TERMINATED, pool.state
    print(f"  graceful shutdown: {pool.stats.completed} completed, {pool.stats.failed} failed")

    # --- 5. submitting after shutdown is an error -------------------------
    try:
        pool.submit(lambda: 1)
        raise AssertionError("a shut-down executor must refuse work")
    except ExecutorShutdownError as exc:
        print(f"  ExecutorShutdownError: {exc}")

    # --- 6. rejection policy: abort ---------------------------------------
    print("== The queue is bounded, so the policy decides what overflow means ==")
    hold = threading.Event()
    abort_pool = ThreadPoolExecutor(pool_size=1, queue_capacity=2,
                                    rejection_policy=AbortPolicy(), name="abort")
    abort_pool.submit(hold.wait, 1.0)          # occupies the only worker
    assert until(lambda: abort_pool.queue_size == 0), "worker should have picked the task up"
    abort_pool.submit(lambda: 1)               # queued
    abort_pool.submit(lambda: 2)               # queued, now full
    try:
        abort_pool.submit(lambda: 3)
        raise AssertionError("AbortPolicy must raise when the queue is full")
    except RejectedExecutionError as exc:
        print(f"  AbortPolicy -> RejectedExecutionError: {exc}")
    assert abort_pool.stats.rejected == 1
    hold.set()
    abort_pool.shutdown(wait=True)
    assert abort_pool.stats.completed == 3, abort_pool.stats

    # --- 7. rejection policy: caller runs ---------------------------------
    hold2 = threading.Event()
    ran_in: list[str] = []
    caller_pool = ThreadPoolExecutor(pool_size=1, queue_capacity=1,
                                     rejection_policy=CallerRunsPolicy(), name="caller")
    caller_pool.submit(hold2.wait, 1.0)
    assert until(lambda: caller_pool.queue_size == 0)
    caller_pool.submit(lambda: ran_in.append(threading.current_thread().name))  # queued
    overflow = caller_pool.submit(lambda: ran_in.append(threading.current_thread().name))
    assert overflow.done(), "CallerRunsPolicy runs the task inline, so it is already done"
    assert ran_in == ["MainThread"], ran_in
    assert caller_pool.stats.caller_ran == 1
    print(f"  CallerRunsPolicy ran the overflow task in {ran_in[0]} (backpressure, no rejection)")
    hold2.set()
    caller_pool.shutdown(wait=True)

    # --- 8. rejection policy: discard oldest ------------------------------
    hold3 = threading.Event()
    stale_pool = ThreadPoolExecutor(pool_size=1, queue_capacity=2,
                                    rejection_policy=DiscardOldestPolicy(), name="stale")
    stale_pool.submit(hold3.wait, 1.0)
    assert until(lambda: stale_pool.queue_size == 0)
    oldest = stale_pool.submit(lambda: "tick-1")
    middle = stale_pool.submit(lambda: "tick-2")
    newest = stale_pool.submit(lambda: "tick-3")   # evicts tick-1
    assert oldest.cancelled(), oldest.state
    assert not middle.cancelled() and not newest.cancelled()
    print(f"  DiscardOldestPolicy dropped {oldest.task_id} to make room for {newest.task_id} "
          f"(discarded={stale_pool.stats.discarded})")
    try:
        oldest.result(timeout=0.1)
        raise AssertionError("a cancelled future must raise")
    except CancelledError as exc:
        print(f"  CancelledError: {exc}")
    hold3.set()
    stale_pool.shutdown(wait=True)
    assert newest.result(timeout=1.0) == "tick-3"

    # --- 9. graceful shutdown drains the queue ----------------------------
    print("== Graceful shutdown finishes queued work; immediate shutdown cancels it ==")
    drain_pool = ThreadPoolExecutor(pool_size=2, queue_capacity=16, name="drain")
    drained = [drain_pool.submit(time.sleep, 0.01) for _ in range(8)]
    drain_pool.shutdown(wait=True, timeout=3.0)
    assert all(f.done() and not f.cancelled() for f in drained)
    assert drain_pool.stats.completed == 8, drain_pool.stats
    print(f"  shutdown(wait=True): all {drain_pool.stats.completed} queued tasks ran")

    # --- 10. immediate shutdown -------------------------------------------
    hold4 = threading.Event()
    kill_pool = ThreadPoolExecutor(pool_size=1, queue_capacity=16, name="kill")
    running = kill_pool.submit(hold4.wait, 1.0)
    assert until(lambda: kill_pool.queue_size == 0)
    queued = [kill_pool.submit(lambda i=i: i) for i in range(5)]
    hold4.set()
    dropped = kill_pool.shutdown_now(timeout=2.0)
    assert len(dropped) == 5, len(dropped)
    assert all(f.cancelled() for f in queued), [f.state for f in queued]
    assert running.result(timeout=1.0) is True, "a task already running is allowed to finish"
    print(f"  shutdown_now(): {len(dropped)} queued tasks cancelled, the running one completed")
    assert kill_pool.state is ExecutorState.TERMINATED

    # --- 11. the point of a pool: bounded concurrency, correct totals ------
    print("== Contention: 200 tasks, 4 workers, one shared counter ==")
    counter = {"n": 0}
    counter_lock = threading.Lock()
    high_water = {"peak": 0, "live": 0}

    def work(_: int) -> None:
        with counter_lock:
            high_water["live"] += 1
            high_water["peak"] = max(high_water["peak"], high_water["live"])
        time.sleep(0.001)
        with counter_lock:
            counter["n"] += 1
            high_water["live"] -= 1

    with ThreadPoolExecutor(pool_size=4, queue_capacity=256, name="load") as busy:
        futures = busy.map(work, range(200))
        wait_all(futures, timeout=4.0)
    assert counter["n"] == 200, counter
    assert high_water["peak"] <= 4, f"more than pool_size tasks ran at once: {high_water['peak']}"
    assert busy.stats.completed == 200 and busy.stats.failed == 0
    print(f"  200 tasks completed, peak concurrency {high_water['peak']} (pool_size=4), "
          f"peak queue depth {busy.stats.peak_queue_depth}")
    assert busy.state is ExecutorState.TERMINATED
    assert busy.active_workers == 0, "every worker thread must have exited"
    print("all thread pool invariants hold")


if __name__ == "__main__":
    demo()
