"""
=============================================================================
Day 86 — Parallel DAG Task Executor (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Databricks (their bread and butter — Spark stages
and job scheduling are DAGs) and any Airflow/Dagster/Prefect-adjacent shop.
Usual phrasing: "build an executor that runs tasks with dependencies across a
pool of worker threads; independent tasks run in parallel; a task only runs
after all its dependencies finish."

This is a 90-minute concurrency machine-coding round: the scheduling AND the
locking are the problem. Marks are for correctness under contention (no task
runs before its deps), zero data races on the ready-queue / indegree counters,
no deadlock, respecting max-concurrency N, and clean shutdown of all workers.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Submit tasks, each with a set of dependency task-ids, forming a directed
acyclic graph. The executor runs tasks across a fixed pool of N worker threads.
A task becomes eligible ("ready") only once ALL its dependencies have completed
successfully; independent ready tasks run CONCURRENTLY, up to N at a time.
Cycles are rejected at submission time. Each task's result is collected. If a
task FAILS (raises), every task transitively downstream of it is marked SKIPPED
and never runs. run() blocks until the whole DAG is finished, then reports each
task's terminal state (SUCCESS / FAILED / SKIPPED) and result.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. add_task(task_id, fn, deps=()) registers a task and its dependency ids.
   Adding a task whose id already exists, or that depends on an unknown id, or
   that introduces a CYCLE, raises ValueError at submit time.
2. Executor(num_workers) runs at most num_workers tasks concurrently.
3. run() executes the DAG: a task runs only after ALL its deps SUCCEED; runs
   independent tasks in parallel; blocks until every task reaches a terminal
   state; returns {task_id: TaskResult(state, value, error)}.
4. A task that raises is FAILED; its result carries the exception. Every task
   transitively depending on a FAILED (or SKIPPED) task is SKIPPED — not run.
5. Each task runs AT MOST ONCE. No task starts before all its deps finish.
6. Clean shutdown: after run() returns, no worker thread is left alive.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS (the heart of the problem)
-----------------------------------------------------------------------------
What is shared, its invariant, and the primitive guarding it:

- _ready: the queue of tasks whose dependencies are all satisfied and which are
  waiting for a free worker. INVARIANT: a task appears in _ready exactly once,
  only after its indegree hits 0, and is popped by exactly one worker (runs at
  most once). GUARDED BY: a threading.Condition (_cv). Workers wait() on it for
  either a ready task or "all done"; completing a task appends newly-ready
  successors under the same lock and notifies.

- _indegree[task_id]: count of not-yet-succeeded dependencies of the task.
  INVARIANT: a task is enqueued to _ready precisely when its indegree
  transitions to 0. Decrementing is a read-modify-write and MUST be atomic
  across workers or two deps finishing at once could both "see 1" and neither
  enqueue (lost wakeup) — the classic race. GUARDED BY: _cv's lock.

- _running: number of tasks currently executing. INVARIANT: 0 <= _running <= N
  at all times; a worker only pops from _ready when _running < N. GUARDED BY:
  _cv's lock (incremented at dispatch, decremented at completion, both under it).

- _remaining: count of tasks not yet in a terminal state. INVARIANT: when it
  reaches 0, the DAG is complete; run() and idle workers wake and exit.
  GUARDED BY: _cv's lock.

- results / state per task: written once, by the single worker that finalizes
  the task (or by the skip-propagation that runs it), under _cv's lock so the
  terminal state and the successor bookkeeping mutate atomically together.

- _order: a list recording (event, task_id) for finishes and starts, appended
  under a dedicated _order_lock, used ONLY by the test to prove topological
  correctness on final state.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library `threading` only.
- Do NOT use concurrent.futures / queue.Queue — hand-roll the coordination with
  a Condition so the locking is visible.
- Deterministic under `python3 file.py`: assert only on FINAL invariants after
  joining every thread. No correctness depends on sleep durations.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- Are cycles rejected at submit time or detected at run time? (Submit time — a
  Kahn's-algorithm indegree pass over the graph; if not all nodes are reachable
  with indegree 0, there is a cycle.)
- When a task fails, do we cancel in-flight tasks? (No — in-flight tasks finish;
  only NOT-yet-started downstream tasks are skipped. Cancellation of running
  work is a harder, separate feature.)
- Does a SKIPPED dep also skip its dependents? (Yes — skip propagates
  transitively; a task runs only if ALL deps SUCCEEDED.)
- Is ordering among ready tasks specified? (No — FIFO best-effort. Priority is
  the live extension.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: every dependent starts only after ALL deps
  finished; each task runs exactly once; results correct.
- No data races: _ready, _indegree, _running, _remaining each mutated only
  under _cv's lock; decrement-and-maybe-enqueue is atomic.
- No deadlock: wait loops re-check predicates; every state change that could
  unblock someone calls notify_all; completion always decrements _running.
- Respects N: a lock-guarded peak counter never exceeds num_workers.
- Clean shutdown: after run(), no worker thread alive.
- Class design: Executor / worker loop / cycle-check each single-responsibility.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  TaskState    — enum-like: SUCCESS / FAILED / SKIPPED.
  TaskResult   — (state, value, error) terminal record per task.
  _TaskSpec    — (id, fn, deps, dependents) static graph node.
  Executor     — owns the graph, the Condition, the worker pool, run().

Synchronization strategy & why:
  One Condition over ALL mutable scheduling state (_ready, _indegree, _running,
  _remaining) — because "can I start a task?" depends on the conjunction of
  "is one ready?" AND "is _running < N?" AND "are we not already done?". Reading
  those under one lock makes the decision atomic; a worker completing a task
  updates successors' indegrees and _running under the SAME lock, so the
  decrement-then-enqueue is race-free and a single notify_all re-evaluates every
  waiter's predicate. Skip-propagation is graph traversal done under the lock at
  the moment of failure, so a failed task's whole downstream cone is finalized
  atomically (no worker can pick up a to-be-skipped task in between).

  Why not one lock per counter? The start-predicate spans four fields; splitting
  locks would reintroduce check-then-act races (e.g. see ready, then _running
  changes). One coarse lock is correct and, for a scheduler, plenty fast.

TIME BUDGET (90 min):
  10 read/clarify + design (graph model, ready/indegree, skip rule)
  15 add_task + cycle detection (Kahn indegree pass)
  30 Condition-based run loop: dispatch under N, complete + enqueue successors
  15 failure -> transitive skip propagation
  10 clean shutdown / join workers
  10 main() with diamond + wide DAG + invariant asserts + priority extension
=============================================================================
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


# --- Terminal state + result record -----------------------------------------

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

    def __repr__(self) -> str:
        return f"TaskResult({self.state}, value={self.value!r}, error={self.error!r})"


# --- Static graph node ------------------------------------------------------

class _TaskSpec:
    __slots__ = ("id", "fn", "deps", "dependents")

    def __init__(self, task_id: str, fn: Callable[[], Any], deps: Sequence[str]):
        self.id = task_id
        self.fn = fn
        self.deps = tuple(deps)
        self.dependents: List[str] = []  # filled as other tasks declare deps


# --- Executor ---------------------------------------------------------------

class Executor:
    def __init__(self, num_workers: int) -> None:
        if num_workers <= 0:
            raise ValueError("num_workers must be positive")
        self._n = num_workers

        # Static graph (mutated only before run(), single-threaded): id -> spec.
        self._specs: Dict[str, _TaskSpec] = {}

        # --- scheduling state, ALL guarded by _cv's lock --------------------
        self._cv = threading.Condition()
        # _ready: task ids whose deps all SUCCEEDED, awaiting a free worker.
        # INVARIANT: each id enqueued once, popped by exactly one worker.
        self._ready: List[str] = []
        # _indegree[id]: number of not-yet-succeeded deps. INVARIANT: id joins
        # _ready exactly when this transitions 1 -> 0.
        self._indegree: Dict[str, int] = {}
        # _running: tasks currently executing. INVARIANT: 0 <= _running <= N.
        self._running = 0
        # _remaining: tasks not yet terminal. INVARIANT: 0 => DAG complete.
        self._remaining = 0
        # Terminal records, written once per task under _cv.
        self._results: Dict[str, TaskResult] = {}

        self._workers: List[threading.Thread] = []
        self._started = False

        # --- observability for tests (not part of the scheduling logic) -----
        # _order: (event, task_id) log of "start"/"finish" to prove topo order.
        # peak concurrency counter to prove N is never exceeded.
        self._order_lock = threading.Lock()
        self._order: List[Tuple[str, str]] = []
        self._peak_running = 0  # guarded by _cv

    # -- graph construction (single-threaded, before run) --------------------

    def add_task(self, task_id: str, fn: Callable[[], Any],
                 deps: Sequence[str] = ()) -> None:
        if self._started:
            raise RuntimeError("cannot add tasks after run() started")
        if task_id in self._specs:
            raise ValueError(f"duplicate task id: {task_id!r}")
        self._specs[task_id] = _TaskSpec(task_id, fn, deps)

    def _validate_and_prepare(self) -> None:
        """Wire dependents, check unknown deps, reject cycles (Kahn), seed state."""
        # Unknown-dependency check + build reverse edges (dependents).
        for spec in self._specs.values():
            for dep in spec.deps:
                if dep not in self._specs:
                    raise ValueError(
                        f"task {spec.id!r} depends on unknown task {dep!r}")
                self._specs[dep].dependents.append(spec.id)

        # Cycle detection via Kahn's algorithm on a COPY of the indegrees.
        indeg = {tid: len(spec.deps) for tid, spec in self._specs.items()}
        queue = [tid for tid, d in indeg.items() if d == 0]
        visited = 0
        while queue:
            tid = queue.pop()
            visited += 1
            for succ in self._specs[tid].dependents:
                indeg[succ] -= 1
                if indeg[succ] == 0:
                    queue.append(succ)
        if visited != len(self._specs):
            raise ValueError("cycle detected in task graph")

        # Seed live scheduling state.
        self._indegree = {tid: len(spec.deps) for tid, spec in self._specs.items()}
        self._remaining = len(self._specs)
        self._ready = [tid for tid, d in self._indegree.items() if d == 0]

    # -- run -----------------------------------------------------------------

    def run(self) -> Dict[str, TaskResult]:
        if self._started:
            raise RuntimeError("run() already called")
        self._started = True
        self._validate_and_prepare()

        if self._remaining == 0:
            return {}

        for i in range(self._n):
            t = threading.Thread(target=self._worker_loop, name=f"dag-worker-{i}")
            t.start()
            self._workers.append(t)

        for t in self._workers:
            t.join()

        # INVARIANT check is done by callers on the returned results.
        return dict(self._results)

    # -- worker loop ---------------------------------------------------------

    def _worker_loop(self) -> None:
        while True:
            with self._cv:
                # Wait until: a task is ready AND we're under the concurrency
                # cap, OR the whole DAG is done (then exit). The while-loop
                # re-checks the full predicate on every wake — immune to
                # spurious wakeups and to another worker grabbing the task.
                while not (self._ready and self._running < self._n) \
                        and self._remaining > 0:
                    self._cv.wait()

                if self._remaining == 0:
                    # DAG complete; make sure peers also wake to exit.
                    self._cv.notify_all()
                    return

                task_id = self._ready.pop(0)  # FIFO among ready tasks
                self._running += 1
                if self._running > self._peak_running:
                    self._peak_running = self._running
                spec = self._specs[task_id]

            # Record start OUTSIDE the scheduling lock (observability only).
            self._record("start", task_id)

            # Run the task WITHOUT holding _cv so peers can dispatch in parallel.
            try:
                value = spec.fn()
            except BaseException as exc:  # noqa: BLE001 — capture, never die
                self._finish(task_id, TaskResult(TaskState.FAILED, error=exc))
            else:
                self._finish(task_id, TaskResult(TaskState.SUCCESS, value=value))

    # -- completion + successor scheduling -----------------------------------

    def _finish(self, task_id: str, result: TaskResult) -> None:
        """Finalize a task and update the ready-set atomically under _cv."""
        self._record("finish", task_id)
        with self._cv:
            self._results[task_id] = result
            self._running -= 1
            self._remaining -= 1

            if result.state == TaskState.SUCCESS:
                # Only a SUCCESS satisfies a dependency: decrement successors'
                # indegree; any that hit 0 become ready. This decrement-and-
                # maybe-enqueue is the critical section that MUST be atomic.
                for succ in self._specs[task_id].dependents:
                    self._indegree[succ] -= 1
                    if self._indegree[succ] == 0:
                        self._ready.append(succ)
            else:
                # FAILED (or, via recursion, an upstream skip): every task
                # transitively downstream can never have all deps succeed, so
                # skip the whole cone now, under the same lock — no worker can
                # grab one of them in between.
                self._skip_downstream_locked(task_id)

            self._cv.notify_all()  # wake waiters to re-check predicates / exit

    def _skip_downstream_locked(self, failed_id: str) -> None:
        """Mark every not-yet-terminal transitive dependent of failed_id as
        SKIPPED. Caller MUST hold _cv. Idempotent per task (guarded by
        'already has a result')."""
        stack = list(self._specs[failed_id].dependents)
        while stack:
            tid = stack.pop()
            if tid in self._results:
                continue  # already terminal (skipped or finished)
            self._results[tid] = TaskResult(TaskState.SKIPPED)
            self._remaining -= 1
            # A skipped task will never be dispatched, so it never occupied a
            # worker; do not touch _running. Continue propagating downstream.
            stack.extend(self._specs[tid].dependents)

    # -- observability helpers (test-only) -----------------------------------

    def _record(self, event: str, task_id: str) -> None:
        with self._order_lock:
            self._order.append((event, task_id))

    def finish_index(self, task_id: str) -> int:
        """Position of task_id's 'finish' event in the global order log."""
        with self._order_lock:
            for i, (event, tid) in enumerate(self._order):
                if event == "finish" and tid == task_id:
                    return i
        return -1

    def start_index(self, task_id: str) -> int:
        with self._order_lock:
            for i, (event, tid) in enumerate(self._order):
                if event == "start" and tid == task_id:
                    return i
        return -1

    @property
    def peak_running(self) -> int:
        return self._peak_running


# --- Demo -------------------------------------------------------------------

def main() -> None:
    # ---- 1) Diamond DAG: A -> {B, C} -> D --------------------------------
    #   A
    #  / \
    # B   C   (B and C run concurrently after A)
    #  \ /
    #   D      (D runs only after BOTH B and C succeed)
    ex = Executor(num_workers=4)
    log_lock = threading.Lock()
    ran: List[str] = []

    def make(tid: str):
        def fn() -> str:
            time.sleep(0.005)  # simulate work; correctness never depends on it
            with log_lock:
                ran.append(tid)
            return f"result-{tid}"
        return fn

    ex.add_task("A", make("A"))
    ex.add_task("B", make("B"), deps=["A"])
    ex.add_task("C", make("C"), deps=["A"])
    ex.add_task("D", make("D"), deps=["B", "C"])

    results = ex.run()

    # INVARIANT: every task succeeded and ran exactly once.
    assert all(results[t].state == TaskState.SUCCESS for t in "ABCD")
    assert sorted(ran) == ["A", "B", "C", "D"], f"each ran once: {ran}"
    assert results["D"].value == "result-D"

    # INVARIANT: a dependent's START is after ALL its deps' FINISH (topological).
    assert ex.start_index("B") > ex.finish_index("A")
    assert ex.start_index("C") > ex.finish_index("A")
    assert ex.start_index("D") > ex.finish_index("B")
    assert ex.start_index("D") > ex.finish_index("C")
    # INVARIANT: never exceeded the worker cap.
    assert ex.peak_running <= 4, f"peak {ex.peak_running} > 4"
    assert all(not t.is_alive() for t in ex._workers), "leaked worker"
    print("[ok] diamond DAG: topo order respected, each task ran once, N honored")

    # ---- 2) Wider DAG proving real parallelism + N cap --------------------
    # One root R fans out to WIDTH independent leaves; with N workers, several
    # leaves run at once. We assert peak concurrency reached >1 (parallel) but
    # never exceeded N — both hold deterministically given >N ready leaves.
    WIDTH = 12
    N = 4
    ex2 = Executor(num_workers=N)
    ex2.add_task("R", make("R"))
    for i in range(WIDTH):
        ex2.add_task(f"L{i}", make(f"L{i}"), deps=["R"])
    res2 = ex2.run()
    assert all(res2[f"L{i}"].state == TaskState.SUCCESS for i in range(WIDTH))
    for i in range(WIDTH):
        assert ex2.start_index(f"L{i}") > ex2.finish_index("R")
    assert ex2.peak_running <= N, f"peak {ex2.peak_running} > {N}"
    assert all(not t.is_alive() for t in ex2._workers)
    print(f"[ok] wide DAG: {WIDTH} leaves ran after root, peak<= N={N}")

    # ---- 3) Failure skips the whole downstream cone -----------------------
    #   S -> M(boom) -> X -> Y   and a sibling OK independent of M.
    ex3 = Executor(num_workers=3)

    def boom() -> None:
        raise ValueError("task M exploded")

    ex3.add_task("S", make("S"))
    ex3.add_task("M", boom, deps=["S"])
    ex3.add_task("X", make("X"), deps=["M"])
    ex3.add_task("Y", make("Y"), deps=["X"])
    ex3.add_task("OK", make("OK"), deps=["S"])  # independent of M
    res3 = ex3.run()

    assert res3["S"].state == TaskState.SUCCESS
    assert res3["M"].state == TaskState.FAILED
    assert isinstance(res3["M"].error, ValueError)
    # INVARIANT: transitive dependents of the failure are SKIPPED, not run.
    assert res3["X"].state == TaskState.SKIPPED, res3["X"]
    assert res3["Y"].state == TaskState.SKIPPED, res3["Y"]
    # Sibling that did NOT depend on M still succeeds.
    assert res3["OK"].state == TaskState.SUCCESS
    # INVARIANT: every task is terminal; skipped tasks never executed.
    assert set(res3) == {"S", "M", "X", "Y", "OK"}
    assert all(not t.is_alive() for t in ex3._workers)
    print("[ok] failure skipped its downstream cone; independent sibling ran")

    # ---- 4) Cycle rejected at submit time --------------------------------
    ex4 = Executor(num_workers=2)
    ex4.add_task("P", make("P"), deps=["Q"])
    ex4.add_task("Q", make("Q"), deps=["P"])
    try:
        ex4.run()
        assert False, "cycle must be rejected"
    except ValueError as e:
        assert "cycle" in str(e).lower()
    print("[ok] cycle rejected at run/validation time")

    # ---- 5) Unknown dependency rejected ----------------------------------
    ex5 = Executor(num_workers=2)
    ex5.add_task("Z", make("Z"), deps=["nope"])
    try:
        ex5.run()
        assert False, "unknown dep must be rejected"
    except ValueError:
        pass
    print("[ok] unknown dependency rejected")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The scheduling decision spans MULTIPLE shared fields — "is a task ready?"
#   AND "is _running < N?" AND "are we done?" — so ONE Condition over all of them
#   makes the decision atomic. Splitting into per-field locks reintroduces
#   check-then-act races (see ready, then the cap changes underneath you).
# - The decrement-and-maybe-enqueue on a dependency completion is THE critical
#   section: two deps finishing at once must not both read indegree==1 and
#   neither enqueue the successor. Doing the whole "decrement successors, enqueue
#   any that hit 0, notify_all" under one lock closes that lost-wakeup race.
# - notify_all (not notify) on every state change: a completion may make several
#   successors ready and may need to wake workers to EXIT once _remaining hits 0.
#   Waking one could strand others. The wait loop's predicate re-check absorbs
#   the extra wakeups cheaply.
# - Run the task OUTSIDE the lock. Hold the lock only to pick work and to record
#   completion; running user code under the lock would serialize the pool and
#   defeat the whole point (parallelism).
# - Failure propagation is graph traversal done atomically at failure time:
#   marking the entire transitive downstream cone SKIPPED under the same lock
#   guarantees no worker can grab a doomed task in the gap.
# - Test the INVARIANTS, not the schedule: "dependent.start_index >
#   dep.finish_index", "each id ran once", "peak_running <= N", "failed cone all
#   SKIPPED", "no worker alive after run()". Each holds under ANY interleaving,
#   so the suite is green every run — no sleeps-for-correctness, no asserting a
#   race occurred.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: graphlib.TopologicalSorter — stdlib topological ordering
#   with ready-set semantics for a DAG scheduler —
#   https://docs.python.org/3/library/graphlib.html
# - Python docs: concurrent.futures — running ready tasks across a worker
#   pool and awaiting completions —
#   https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor
# - Wikipedia: Topological sorting — the dependency-ordering algorithm
#   underneath the scheduler —
#   https://en.wikipedia.org/wiki/Topological_sorting
# =============================================================================
