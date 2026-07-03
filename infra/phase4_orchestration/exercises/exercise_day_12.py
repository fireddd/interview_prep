"""
Exercise — Day 12: Airflow DAGs, Scheduling, Retries & Backfills

Asked (in various forms) at: Airbnb, Stripe, Robinhood, Databricks.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a tiny DAG scheduler (a MODEL of Airflow) that:
  1. Holds a DAG of tasks with dependencies and produces a DETERMINISTIC
     topological order (raising on a cycle).
  2. Runs a DAG for a given `logical_date`, running a task only when all its
     upstreams succeeded, retrying failed tasks, and threading XComs downstream.
  3. BACKFILLS the DAG across a list of logical dates.

Tasks must be IDEMPOTENT and keyed to `logical_date` (never wall-clock), so
retries and backfills re-run safely.

Then the EXTENSION: add a `pool` limit so at most N tasks may be "running"
concurrently (model pool saturation), asserting the scheduler never exceeds it.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must Airflow tasks be idempotent, and what makes a task idempotent in
    practice?
Q2. What is `logical_date` (execution_date) and why must a task key off it rather
    than `datetime.now()`?
Q3. How does a backfill work, and why is it correct only if tasks are idempotent?
Q4. (WHEN-NOT / WHAT-TO-MONITOR) Name a workload you would NOT put on Airflow and
    what you'd use instead — and name the single metric whose failure means
    NOTHING runs (the first thing you alert on), and why.
Q5. Why should XComs carry only small values, and what do you pass instead for a
    large dataset produced by one task and consumed by another?

--- ANSWERS ---
A1. Because Airflow WILL re-run tasks — on retry and on backfill. A non-idempotent
    task (e.g. "append 1000 rows", or one that reads `now()`) double-counts or
    drifts on a rerun. In practice, make a run a pure function of its data
    interval: OVERWRITE the target partition or UPSERT by key, so re-running
    yields the same result.
A2. `logical_date` is the START of the data interval a DAG run covers; the run is
    triggered after that interval ends. Keying off it (not wall-clock) makes a run
    a pure function of its interval, so the 2026-06-01 run always processes
    2026-06-01 regardless of WHEN it actually executes — which is what makes
    backfills and reruns correct.
A3. A backfill runs the DAG for a RANGE of past intervals. Because each run is
    parameterized by its `logical_date` and each task is idempotent, you get
    correct, non-duplicated output for every date; without idempotency the
    reruns would double-count or corrupt the target.
A4. NOT Airflow: long-running event-driven business workflows that block on a
    human for days (use Temporal / Step Functions); low-latency streaming (use
    Flink); thousands of tiny sub-second tasks (saturates the metadata DB — use a
    queue). The first alert is the SCHEDULER HEARTBEAT: if the scheduler stops
    beating, nothing gets scheduled at all — every pipeline silently stalls with
    no failures, just nothing running.
A5. XComs are stored in the metadata DB; large payloads bloat and slow the DB that
    the whole deployment depends on. For big data, pass a POINTER — e.g. an S3 /
    object-store path or a table/partition name — and let the downstream task read
    the data from there.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass
class Task:
    task_id: str
    run: Callable
    upstream: list = field(default_factory=list)
    retries: int = 0


class DAG:
    def __init__(self, dag_id: str):
        # TODO(you): dag_id, tasks dict
        raise NotImplementedError

    def add(self, task: Task) -> Task:
        raise NotImplementedError

    def set_downstream(self, upstream_id: str, downstream_id: str) -> None:
        raise NotImplementedError

    def topological_order(self) -> list:
        # TODO(you): Kahn's algorithm; deterministic tie-break by id; raise on cycle
        raise NotImplementedError


class Scheduler:
    def run_once(self, dag: DAG, logical_date: str) -> dict:
        # TODO(you): walk topo order; run a task only if all upstreams succeeded,
        # else mark it "upstream_failed"; retry up to task.retries; thread XComs
        # (a task's return value keyed by task_id). Return a dict:
        # {"state": "success"|"failed", "xcom": {...}, "results": {tid: state}}.
        raise NotImplementedError

    def backfill(self, dag: DAG, dates: list) -> list:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _DAG:
    def __init__(self, dag_id: str):
        self.dag_id = dag_id
        self._tasks: dict[str, Task] = {}

    def add(self, task: Task) -> Task:
        if task.task_id in self._tasks:
            raise ValueError(f"duplicate {task.task_id}")
        self._tasks[task.task_id] = task
        return task

    def set_downstream(self, up: str, down: str) -> None:
        self._tasks[down].upstream.append(up)

    def tasks(self):
        return self._tasks

    def topological_order(self) -> list:
        indeg = {t: 0 for t in self._tasks}
        for task in self._tasks.values():
            for _ in task.upstream:
                indeg[task.task_id] += 1
        ready = sorted(t for t, d in indeg.items() if d == 0)
        order = []
        while ready:
            tid = ready.pop(0)
            order.append(tid)
            for other in self._tasks.values():
                if tid in other.upstream:
                    indeg[other.task_id] -= 1
                    if indeg[other.task_id] == 0:
                        ready.append(other.task_id)
            ready.sort()
        if len(order) != len(self._tasks):
            raise ValueError("cycle — not a DAG")
        return order


class _Scheduler:
    def __init__(self, pool_limit: Optional[int] = None):
        self.pool_limit = pool_limit
        self.max_concurrent_seen = 0

    def _run_task(self, task, ctx):
        for attempt in range(1, task.retries + 2):
            try:
                return "success", task.run(ctx), attempt
            except Exception:
                if attempt == task.retries + 1:
                    return "failed", None, attempt

    def run_once(self, dag: _DAG, logical_date: str) -> dict:
        order = dag.topological_order()
        xcom: dict = {}
        results: dict = {}
        running = 0
        for tid in order:
            task = dag.tasks()[tid]
            if not all(results.get(u) == "success" for u in task.upstream):
                results[tid] = "upstream_failed"
                continue
            # EXTENSION: model a pool cap on concurrent running tasks.
            running += 1
            if self.pool_limit is not None:
                assert running <= self.pool_limit, "pool exceeded"
            self.max_concurrent_seen = max(self.max_concurrent_seen, running)
            ctx = {"logical_date": logical_date, "xcom": xcom}
            state, value, _ = self._run_task(task, ctx)
            running -= 1
            results[tid] = state
            if state == "success" and value is not None:
                xcom[tid] = value
        state = "failed" if any(s != "success" for s in results.values()) \
            else "success"
        return {"state": state, "xcom": xcom, "results": results,
                "logical_date": logical_date}

    def backfill(self, dag: _DAG, dates: list) -> list:
        return [self.run_once(dag, d) for d in dates]


def _build_dag() -> _DAG:
    dag = _DAG("etl")

    def extract(ctx):
        return sum(int(c) for c in ctx["logical_date"] if c.isdigit())

    def transform(ctx):
        return ctx["xcom"]["extract"] * 10

    def load(ctx):
        return f"load<-{ctx['logical_date']}:{ctx['xcom']['transform']}"

    dag.add(Task("extract", extract))
    dag.add(Task("transform", transform))
    dag.add(Task("load", load))
    dag.set_downstream("extract", "transform")
    dag.set_downstream("transform", "load")
    return dag


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    dag = _build_dag()

    # 1. topological order honors edges.
    order = dag.topological_order()
    assert order == ["extract", "transform", "load"]

    # 2. run once: XComs thread through; digit-sum of 2026-06-01 = 17.
    run = _Scheduler().run_once(dag, "2026-06-01")
    assert run["state"] == "success"
    assert run["xcom"]["extract"] == 17
    assert run["xcom"]["transform"] == 170
    assert run["xcom"]["load"] == "load<-2026-06-01:170"

    # 3. cycle is rejected.
    bad = _DAG("bad")
    bad.add(Task("a", lambda c: 1))
    bad.add(Task("b", lambda c: 1))
    bad.set_downstream("a", "b")
    bad.set_downstream("b", "a")
    try:
        bad.topological_order()
        assert False, "expected cycle error"
    except ValueError:
        pass

    # 4. retry then success; upstream failure blocks downstream.
    attempts = {"n": 0}

    def flaky(ctx):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("transient")
        return "ok"

    rdag = _DAG("r")
    rdag.add(Task("flaky", flaky, retries=3))
    rdag.add(Task("after", lambda c: "ran"))
    rdag.set_downstream("flaky", "after")
    rrun = _Scheduler().run_once(rdag, "2026-06-02")
    assert rrun["results"]["flaky"] == "success"
    assert rrun["results"]["after"] == "success"
    assert attempts["n"] == 3

    fdag = _DAG("f")
    fdag.add(Task("boom", lambda c: (_ for _ in ()).throw(ValueError()), retries=1))
    fdag.add(Task("downstream", lambda c: "ran"))
    fdag.set_downstream("boom", "downstream")
    frun = _Scheduler().run_once(fdag, "2026-06-02")
    assert frun["results"]["boom"] == "failed"
    assert frun["results"]["downstream"] == "upstream_failed"
    assert frun["state"] == "failed"

    # 5. backfill over dates: correct, distinct per-date output.
    runs = _Scheduler().backfill(dag, ["2026-06-01", "2026-06-02", "2026-06-03"])
    labels = [r["xcom"]["load"] for r in runs]
    assert labels == ["load<-2026-06-01:170", "load<-2026-06-02:180",
                      "load<-2026-06-03:190"]

    # 6. idempotency: same date, same output every run.
    outs = [_Scheduler().run_once(dag, "2026-06-01")["xcom"] for _ in range(4)]
    assert all(o == outs[0] for o in outs)

    # 7. EXTENSION: pool limit never exceeded (single-threaded here -> max 1).
    sched = _Scheduler(pool_limit=1)
    sched.run_once(dag, "2026-06-01")
    assert sched.max_concurrent_seen <= 1


if __name__ == "__main__":
    tests()
    print("All tests passed.")
