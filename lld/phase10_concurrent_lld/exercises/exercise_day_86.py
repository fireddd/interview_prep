"""
Machine Coding Exercise — Day 86: Parallel DAG Task Executor
Time limit: 90 minutes

Asked (in various forms) at: Databricks (Spark stage scheduling and job DAGs are
their core) and any Airflow / Dagster / Prefect-adjacent shop. Usual phrasing:
"run tasks with dependencies across a pool of worker threads; independent tasks
run in parallel; a task runs only after all its dependencies complete."

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Submit tasks, each with a set of dependency ids, forming a DAG. An executor runs
the DAG across N worker threads: a task runs only after ALL its deps SUCCEED;
independent ready tasks run concurrently, up to N at once; cycles and unknown
deps are rejected; each task's result is collected; a failed task SKIPS its
whole transitive downstream cone. run() blocks until every task is terminal.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. add_task(task_id, fn, deps=()) — reject duplicate id (ValueError). Unknown
   dep and cycle are rejected when run() validates the graph (ValueError).
2. Executor(num_workers) runs at most num_workers tasks concurrently.
3. run() -> {task_id: TaskResult(state, value, error)}; blocks until all done.
4. A task runs only after ALL deps SUCCEED; each task runs at most once.
5. A raised task is FAILED; every transitive dependent becomes SKIPPED (not run).
6. Clean shutdown: no worker alive after run() returns.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- Guard the ready-queue, per-task indegree counters, the running-count and the
  remaining-count with ONE threading.Condition. "Can I start a task?" =
  (a task is ready) AND (running < N) AND (not done) — a conjunction over
  several fields, so read/update them atomically under one lock.
- On a task's SUCCESS, decrement each successor's indegree and enqueue any that
  hit 0 — this decrement-and-maybe-enqueue MUST be atomic or a lost wakeup can
  strand a task forever.
- Run the task body OUTSIDE the lock so workers actually run in parallel.
- notify_all on every state change (a completion may ready several successors,
  and reaching 0 remaining must wake idle workers so they EXIT).

-----------------------------------------------------------------------------
EXTENSION (after the core works)
-----------------------------------------------------------------------------
Give each task a priority; among currently-ready tasks, dispatch highest
priority first. Only the ready-set's pop policy changes (a heap instead of
FIFO) — the locking and scheduling invariants stay identical.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (no task starts before its deps finish; each runs
once) | no data races (ready/indegree/running/remaining all under one lock;
decrement+enqueue atomic) | no deadlock (wait loop re-checks predicate; every
change notify_all; completion always decrements running) | respects N (peak
counter never exceeds num_workers) | clean shutdown (no worker alive after run).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why put the ready-queue, indegree counters, running-count AND remaining-count
    under ONE Condition rather than a separate lock per field?
Q2. Two dependencies of task D finish at almost the same instant. What exactly
    goes wrong if the "decrement D's indegree; if 0 enqueue D" step is not done
    atomically under the lock?
Q3. Why notify_all rather than notify when a task completes?
Q4. Why must the task's function run OUTSIDE the Condition's lock?
Q5. On failure, why mark the entire downstream cone SKIPPED under the SAME lock
    as the completion, instead of letting each dependent discover it later?

--- ANSWERS ---
A1. The start-predicate is a conjunction spanning all four fields. Reading them
    under one lock makes "should I start a task?" a single atomic decision;
    per-field locks reintroduce check-then-act races (you see a ready task, then
    running changes, or remaining hits 0) and complicate ordering/deadlock.
A2. Both completing workers could read indegree==1, each compute "not zero yet,"
    and neither enqueue D — a lost wakeup: D is ready in reality but never put on
    the queue, so no worker ever runs it and run() hangs. Atomic
    decrement-then-test-then-enqueue under the lock prevents the interleaving.
A3. One completion can make SEVERAL successors ready (needing several workers),
    and the completion that drives remaining to 0 must wake ALL idle workers so
    they re-check the predicate and EXIT. notify would wake just one and strand
    the rest. The wait-loop predicate re-check absorbs the surplus wakeups.
A4. Holding the lock during user code serializes the pool — only one task could
    run at a time, destroying the parallelism that is the whole point. Hold the
    lock only to select work and to record completion; release it to execute.
A5. Doing it atomically at failure time guarantees no worker can pick up a doomed
    task in the gap between "M failed" and "X marked skipped." A lazy approach
    risks X being dispatched (its indegree logic never fires because M never
    succeeded) or needs extra per-dispatch checks; eager skip under the lock is
    simplest and race-free.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class TaskState:
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class TaskResult:
    __slots__ = ("state", "value", "error")

    def __init__(self, state: str, value: Any = None,
                 error: Optional[BaseException] = None) -> None:
        self.state = state
        self.value = value
        self.error = error


class Executor:
    def __init__(self, num_workers: int) -> None:
        # TODO(you): store N; graph dict; Condition; ready list; indegree dict;
        # running/remaining counters; results dict; worker list.
        raise NotImplementedError

    def add_task(self, task_id: str, fn: Callable[[], Any],
                 deps: Sequence[str] = ()) -> None:
        # TODO(you): reject duplicate id; record (fn, deps).
        raise NotImplementedError

    def run(self) -> Dict[str, "TaskResult"]:
        # TODO(you): validate (unknown dep + cycle via Kahn); seed indegree /
        # ready / remaining; spawn N workers; join; return results.
        raise NotImplementedError

    def _worker_loop(self) -> None:
        # TODO(you): wait until (ready and running<N) or done; pop; run outside
        # the lock; on success decrement successors + enqueue newly-ready; on
        # failure skip the downstream cone; notify_all.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefSpec:
    __slots__ = ("id", "fn", "deps", "dependents")

    def __init__(self, task_id, fn, deps):
        self.id = task_id
        self.fn = fn
        self.deps = tuple(deps)
        self.dependents: List[str] = []


class _RefExecutor:
    def __init__(self, num_workers: int) -> None:
        if num_workers <= 0:
            raise ValueError("num_workers must be positive")
        self._n = num_workers
        self._specs: Dict[str, _RefSpec] = {}
        self._cv = threading.Condition()
        self._ready: List[str] = []          # guarded by _cv
        self._indegree: Dict[str, int] = {}  # guarded by _cv
        self._running = 0                    # guarded by _cv, 0<=_running<=N
        self._remaining = 0                  # guarded by _cv
        self._results: Dict[str, TaskResult] = {}  # guarded by _cv
        self._workers: List[threading.Thread] = []
        self._started = False
        # observability (test-only)
        self._order_lock = threading.Lock()
        self._order: List[Tuple[str, str]] = []
        self._peak = 0                       # guarded by _cv

    def add_task(self, task_id, fn, deps=()):
        if self._started:
            raise RuntimeError("cannot add after run")
        if task_id in self._specs:
            raise ValueError(f"duplicate task id {task_id!r}")
        self._specs[task_id] = _RefSpec(task_id, fn, deps)

    def _prepare(self):
        for spec in self._specs.values():
            for dep in spec.deps:
                if dep not in self._specs:
                    raise ValueError(f"unknown dep {dep!r} of {spec.id!r}")
                self._specs[dep].dependents.append(spec.id)
        # Kahn cycle check on a copy of indegrees.
        indeg = {t: len(s.deps) for t, s in self._specs.items()}
        stack = [t for t, d in indeg.items() if d == 0]
        seen = 0
        while stack:
            t = stack.pop()
            seen += 1
            for succ in self._specs[t].dependents:
                indeg[succ] -= 1
                if indeg[succ] == 0:
                    stack.append(succ)
        if seen != len(self._specs):
            raise ValueError("cycle detected in task graph")
        self._indegree = {t: len(s.deps) for t, s in self._specs.items()}
        self._remaining = len(self._specs)
        self._ready = [t for t, d in self._indegree.items() if d == 0]

    def run(self):
        if self._started:
            raise RuntimeError("run already called")
        self._started = True
        self._prepare()
        if self._remaining == 0:
            return {}
        for i in range(self._n):
            th = threading.Thread(target=self._worker_loop, name=f"w{i}")
            th.start()
            self._workers.append(th)
        for th in self._workers:
            th.join()
        return dict(self._results)

    def _record(self, event, tid):
        with self._order_lock:
            self._order.append((event, tid))

    def _worker_loop(self):
        while True:
            with self._cv:
                while not (self._ready and self._running < self._n) \
                        and self._remaining > 0:
                    self._cv.wait()
                if self._remaining == 0:
                    self._cv.notify_all()
                    return
                tid = self._ready.pop(0)
                self._running += 1
                if self._running > self._peak:
                    self._peak = self._running
                spec = self._specs[tid]
            self._record("start", tid)
            try:
                value = spec.fn()
            except BaseException as exc:
                self._finish(tid, TaskResult(TaskState.FAILED, error=exc))
            else:
                self._finish(tid, TaskResult(TaskState.SUCCESS, value=value))

    def _finish(self, tid, result):
        self._record("finish", tid)
        with self._cv:
            self._results[tid] = result
            self._running -= 1
            self._remaining -= 1
            if result.state == TaskState.SUCCESS:
                for succ in self._specs[tid].dependents:
                    self._indegree[succ] -= 1
                    if self._indegree[succ] == 0:
                        self._ready.append(succ)
            else:
                stack = list(self._specs[tid].dependents)
                while stack:
                    d = stack.pop()
                    if d in self._results:
                        continue
                    self._results[d] = TaskResult(TaskState.SKIPPED)
                    self._remaining -= 1
                    stack.extend(self._specs[d].dependents)
            self._cv.notify_all()

    # test helpers
    def finish_index(self, tid):
        with self._order_lock:
            for i, (e, t) in enumerate(self._order):
                if e == "finish" and t == tid:
                    return i
        return -1

    def start_index(self, tid):
        with self._order_lock:
            for i, (e, t) in enumerate(self._order):
                if e == "start" and t == tid:
                    return i
        return -1

    @property
    def peak_running(self):
        return self._peak


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    log_lock = threading.Lock()

    def make(ran, tid):
        def fn():
            time.sleep(0.004)
            with log_lock:
                ran.append(tid)
            return f"r-{tid}"
        return fn

    # 1) Diamond A -> {B,C} -> D
    ran: List[str] = []
    ex = _RefExecutor(4)
    ex.add_task("A", make(ran, "A"))
    ex.add_task("B", make(ran, "B"), deps=["A"])
    ex.add_task("C", make(ran, "C"), deps=["A"])
    ex.add_task("D", make(ran, "D"), deps=["B", "C"])
    res = ex.run()
    assert all(res[t].state == TaskState.SUCCESS for t in "ABCD")
    assert sorted(ran) == ["A", "B", "C", "D"]
    assert ex.start_index("B") > ex.finish_index("A")
    assert ex.start_index("C") > ex.finish_index("A")
    assert ex.start_index("D") > ex.finish_index("B")
    assert ex.start_index("D") > ex.finish_index("C")
    assert ex.peak_running <= 4
    assert all(not t.is_alive() for t in ex._workers)

    # 2) Wide DAG: root -> WIDTH leaves, peak <= N
    WIDTH, N = 12, 4
    ran2: List[str] = []
    ex2 = _RefExecutor(N)
    ex2.add_task("R", make(ran2, "R"))
    for i in range(WIDTH):
        ex2.add_task(f"L{i}", make(ran2, f"L{i}"), deps=["R"])
    res2 = ex2.run()
    assert all(res2[f"L{i}"].state == TaskState.SUCCESS for i in range(WIDTH))
    for i in range(WIDTH):
        assert ex2.start_index(f"L{i}") > ex2.finish_index("R")
    assert ex2.peak_running <= N
    assert all(not t.is_alive() for t in ex2._workers)

    # 3) Failure skips downstream cone; independent sibling still runs
    ran3: List[str] = []
    ex3 = _RefExecutor(3)

    def boom():
        raise ValueError("M boom")

    ex3.add_task("S", make(ran3, "S"))
    ex3.add_task("M", boom, deps=["S"])
    ex3.add_task("X", make(ran3, "X"), deps=["M"])
    ex3.add_task("Y", make(ran3, "Y"), deps=["X"])
    ex3.add_task("OK", make(ran3, "OK"), deps=["S"])
    res3 = ex3.run()
    assert res3["S"].state == TaskState.SUCCESS
    assert res3["M"].state == TaskState.FAILED
    assert isinstance(res3["M"].error, ValueError)
    assert res3["X"].state == TaskState.SKIPPED
    assert res3["Y"].state == TaskState.SKIPPED
    assert res3["OK"].state == TaskState.SUCCESS
    assert "X" not in ran3 and "Y" not in ran3
    assert all(not t.is_alive() for t in ex3._workers)

    # 4) Cycle rejected
    ex4 = _RefExecutor(2)
    ex4.add_task("P", make([], "P"), deps=["Q"])
    ex4.add_task("Q", make([], "Q"), deps=["P"])
    try:
        ex4.run()
        assert False
    except ValueError as e:
        assert "cycle" in str(e).lower()

    # 5) Unknown dep rejected
    ex5 = _RefExecutor(2)
    ex5.add_task("Z", make([], "Z"), deps=["nope"])
    try:
        ex5.run()
        assert False
    except ValueError:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
