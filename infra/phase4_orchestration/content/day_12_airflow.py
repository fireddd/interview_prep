"""
=============================================================================
Day 12 — Apache Airflow: DAGs, Scheduler/Executor, Backfills & Idempotency
=============================================================================

Probed at: Airbnb (Airflow was born there), Stripe, Robinhood, Lyft, Reddit,
Databricks, Snap, Astronomer.

Airflow is a SCHEDULER + ORCHESTRATOR for BATCH DATA PIPELINES. You declare a
DAG (Directed Acyclic Graph) of TASKS with dependencies; the scheduler decides,
for each scheduling interval, which tasks are ready (all upstreams succeeded) and
hands them to an EXECUTOR to run. Its defining traits: pipelines-as-Python-code,
scheduling over DATE PARTITIONS (each run owns a data interval), first-class
BACKFILL of historical intervals, and per-task RETRIES — which is exactly why
every task must be IDEMPOTENT.

Python cannot run a real Airflow deployment (that needs a scheduler process, a
metadata DB, an executor, and workers). Below is an IN-PROCESS SIMULATION of the
core mechanism: build a DAG, TOPOLOGICALLY schedule it honoring dependencies,
retry a flaky task, and BACKFILL the DAG across several logical dates.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Components:

  DAG           — a Python file defining tasks + dependencies. Parsed repeatedly
                  by the scheduler (so parse time is a real cost).
  SCHEDULER     — a loop that, per DAG, creates a DAG RUN for each due schedule
                  interval, then walks the graph marking tasks whose upstreams
                  all succeeded as "ready", and enqueues them.
  EXECUTOR      — how tasks actually run:
                    LocalExecutor      — subprocesses on the scheduler host.
                    CeleryExecutor     — a pool of worker nodes via a broker.
                    KubernetesExecutor — one pod per task (isolation, scale).
  WORKERS       — run the task's operator code and report success/failure.
  METADATA DB   — Postgres/MySQL: the source of truth for task/DAG-run state.
  OPERATORS     — a task's "what to do": PythonOperator, BashOperator,
                  SQL/transfer operators, etc.
  SENSORS       — operators that WAIT for a condition (a file/partition to land);
                  "poke" or "reschedule" mode. A sensor stuck poking eats a slot.
  XComs         — small cross-task messages (a return value pushed to the DB and
                  pulled downstream). For big data, pass a POINTER (an S3 path),
                  not the data.

Scheduling & dates (the part people get wrong):

    schedule_interval="@daily". A run's `logical_date` (a.k.a. execution_date) is
    the START of the data interval it covers; it is triggered AFTER that interval
    ENDS. The @daily run for 2026-06-01 fires at ~2026-06-02 00:00 and should
    process 2026-06-01's data. Tasks read `logical_date` — never `datetime.now()`
    — so a run is a pure function of its interval and can be re-run identically.

    DAG for "etl":  extract >> transform >> [load_db, load_cache]

        extract ──► transform ──► load_db
                             └───► load_cache

    Topological order respects edges; independent leaves (load_db, load_cache)
    can run in parallel (subject to pool/parallelism limits).

BACKFILL = run the DAG for a range of PAST intervals (e.g. re-process all of last
month after a bug fix). Because each run is parameterized by its logical_date and
tasks are idempotent, backfilling is just "run intervals [d0..dN]" and get
identical, correct output — no double-counting, no drift.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- SCHEDULED BATCH ETL / ELT over date partitions: "every night, pull yesterday's
  events, transform, load the warehouse table for that day."
- Data pipelines with clear task DEPENDENCIES and the need to BACKFILL history
  when logic changes or a source is late.
- Orchestrating heterogeneous steps (a Spark job, a dbt run, a warehouse query, a
  data-quality check) with retries, alerting, and a UI showing per-day status.
- ML/analytics pipelines on a cadence (nightly feature builds, report refreshes)
  where lineage across date partitions and reruns matter.
- When you want pipelines as reviewable CODE with a rich operator ecosystem and a
  visible run history / SLA tracking.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- LONG-RUNNING, STATEFUL, EVENT-DRIVEN BUSINESS WORKFLOWS ("charge, wait 3 days
  for a human, then ship"). Airflow's unit is a scheduled batch run, not a durable
  process that blocks on a signal for weeks.
  USE INSTEAD: Temporal (Day 11) or a managed state machine (Step Functions).
- LOW-LATENCY / STREAMING work (sub-second, continuous). The scheduler loop and
  per-task overhead make Airflow the wrong tool for real-time.
  USE INSTEAD: Kafka + Flink/Kafka Streams (Days 1, 5, 7).
- HIGH-FREQUENCY tiny tasks (thousands of sub-second tasks per minute). Scheduler
  and DB write overhead dominate; you'll saturate the metadata DB.
  USE INSTEAD: a queue + workers (Celery/SQS) or a stream processor.
- Passing LARGE DATA between tasks via XCom. XComs live in the metadata DB; big
  payloads bloat and slow it. Pass a reference (an object-store path) instead.
- NON-IDEMPOTENT tasks. Airflow retries and backfills WILL re-run a task; if
  "append 1000 rows" isn't idempotent you double-count. Anti-pattern: relying on
  `datetime.now()` or appending without an idempotency key / partition overwrite.
- Sensors in `poke` mode holding worker slots for hours (sensor deadlock).
  USE INSTEAD: `reschedule` mode or deferrable operators (the triggerer).

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
The one that pages you at 3am:
  • SCHEDULER HEARTBEAT / liveness (`scheduler_heartbeat`). If the scheduler
    stops beating, NOTHING gets scheduled — every pipeline silently stalls with
    no failures, just nothing running. Alert on a stale heartbeat first.

Also watch:
  • DAG PARSE TIME (`dag_processing.total_parse_time`, per-file import time). The
    scheduler re-parses DAG files constantly; a slow/heavy DAG file (top-level DB
    calls, big imports) throttles scheduling for the WHOLE deployment.
  • TASK DURATION vs SLA (`sla_miss`, per-task run time). SLA misses mean the
    day's data is late — page data consumers who depend on it.
  • QUEUE DEPTH / executor open slots (`executor.open_slots`,
    `executor.queued_tasks`, `executor.running_tasks`). Deep queue = workers
    undersized; tasks wait, everything runs late.
  • POOL SATURATION (`pool.open_slots`, `pool.used_slots`). A saturated pool (e.g.
    a DB-connection pool) serializes tasks and hides as "slow", not "failed".
  • TASK FAILURE / RETRY rates and `dagrun.duration`. Distinguish a flapping task
    (retries succeeding) from a hard failure. Rising retries = an unstable source.
  • Scheduler-to-worker LAG and metadata-DB latency (the DB is the source of
    truth; if it's slow, scheduling and the UI are slow).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why must Airflow tasks be idempotent?"
A: Retries and backfills re-run tasks. If a task isn't idempotent (e.g. it
   appends rows or reads `now()`), a rerun double-counts or produces different
   output. Make each run a pure function of its `logical_date`: overwrite the
   target partition or upsert by key so re-running is a no-op-equivalent.

Q: "What is logical_date / execution_date and why not use datetime.now()?"
A: Each DAG run owns a data interval; `logical_date` is that interval's start.
   Tasks must key off it, not wall-clock, so a run for 2026-06-01 always
   processes 2026-06-01 regardless of when it actually runs — that's what makes
   backfills correct.

Q: "How does a backfill work and when do you run one?"
A: You run the DAG for a range of past intervals. Because each run is
   parameterized by its interval and tasks are idempotent, you get correct,
   non-duplicated output. Run one after fixing a bug, adding a column, or
   recovering from a late/broken source.

Q: "LocalExecutor vs Celery vs Kubernetes executor?"
A: Local = subprocesses on one host (simple, small scale). Celery = a fixed pool
   of workers via a broker (horizontal scale, warm workers). Kubernetes = one pod
   per task (isolation, elastic, per-task resources; pod startup latency).

Q: "Airflow vs Temporal?"
A: Airflow = scheduled batch DAGs over date partitions with backfills (data
   pipelines). Temporal = durable, long-running, event-driven workflows that
   survive crashes and block on signals for weeks (business processes). Different
   tools; see Day 13.

Q: "What do you alert on?"
A: Scheduler heartbeat first (no heartbeat = nothing runs), then DAG parse time,
   SLA misses, executor queue depth, and pool saturation.

=============================================================================
SIMULATION — a tiny DAG scheduler (a MODEL of Airflow, not the real engine)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


# --- A task in the DAG --------------------------------------------------------

@dataclass
class Task:
    """One node: an id, the callable it runs (an 'operator'), retry budget, and
    the ids of its upstream dependencies."""
    task_id: str
    run: Callable[["TaskContext"], object]
    upstream: list[str] = field(default_factory=list)
    retries: int = 0


@dataclass
class TaskContext:
    """What a task is allowed to read. Crucially, `logical_date` — NOT wall-clock
    — so the task is a pure function of its data interval (idempotency + backfill).
    `xcom` carries small values pulled from upstream tasks."""
    logical_date: str
    xcom: dict[str, object]


# --- The DAG: tasks + a topological order -------------------------------------

class DAG:
    """A Directed Acyclic Graph of tasks with dependency edges. Provides the
    topological order the scheduler uses to decide readiness."""

    def __init__(self, dag_id: str, schedule: str = "@daily"):
        self.dag_id = dag_id
        self.schedule = schedule
        self._tasks: dict[str, Task] = {}

    def add(self, task: Task) -> Task:
        if task.task_id in self._tasks:
            raise ValueError(f"duplicate task {task.task_id}")
        self._tasks[task.task_id] = task
        return task

    def set_downstream(self, upstream_id: str, downstream_id: str) -> None:
        """upstream_id >> downstream_id : downstream waits for upstream."""
        self._tasks[downstream_id].upstream.append(upstream_id)

    def tasks(self) -> dict[str, Task]:
        return self._tasks

    def topological_order(self) -> list[str]:
        """Kahn's algorithm. Raises if the graph has a cycle (not a DAG).
        Ties are broken by task_id so the order is DETERMINISTIC."""
        indeg = {tid: 0 for tid in self._tasks}
        for t in self._tasks.values():
            for _ in t.upstream:
                indeg[t.task_id] += 1
        ready = sorted(tid for tid, d in indeg.items() if d == 0)
        order: list[str] = []
        while ready:
            tid = ready.pop(0)
            order.append(tid)
            # Decrement indegree of everyone who depended on tid.
            for other in self._tasks.values():
                if tid in other.upstream:
                    indeg[other.task_id] -= 1
                    if indeg[other.task_id] == 0:
                        ready.append(other.task_id)
            ready.sort()
        if len(order) != len(self._tasks):
            raise ValueError("DAG has a cycle — not a valid DAG")
        return order


# --- Executor: runs a task with retries (idempotency makes retries safe) ------

@dataclass
class TaskResult:
    task_id: str
    state: str                 # "success" or "failed"
    attempts: int
    value: object = None


class Executor:
    """Runs one task, retrying up to `task.retries` times. Records attempts.
    This is where Airflow's Local/Celery/Kubernetes executors differ in the real
    system; here we just call the function in-process."""

    def run(self, task: Task, ctx: TaskContext) -> TaskResult:
        last_err: Optional[Exception] = None
        for attempt in range(1, task.retries + 2):     # 1 try + `retries` retries
            try:
                value = task.run(ctx)
                return TaskResult(task.task_id, "success", attempt, value)
            except Exception as err:
                last_err = err
        return TaskResult(task.task_id, "failed", task.retries + 1, last_err)


# --- Scheduler: creates a DAG run per interval, honors dependencies -----------

@dataclass
class DagRun:
    """The execution of a DAG for one logical_date. Holds per-task results and
    the shared XCom space for that run."""
    dag_id: str
    logical_date: str
    results: dict[str, TaskResult] = field(default_factory=dict)
    xcom: dict[str, object] = field(default_factory=dict)

    @property
    def state(self) -> str:
        if any(r.state == "failed" for r in self.results.values()):
            return "failed"
        return "success"


class Scheduler:
    """Walks the DAG in dependency order, runs a task only when ALL its upstreams
    succeeded (else marks it upstream_failed/skipped), and threads XComs through.
    This mirrors Airflow's core scheduling decision."""

    def __init__(self, executor: Optional[Executor] = None):
        self._executor = executor or Executor()

    def run_once(self, dag: DAG, logical_date: str) -> DagRun:
        run = DagRun(dag.dag_id, logical_date)
        order = dag.topological_order()
        for tid in order:
            task = dag.tasks()[tid]
            # Ready only if every upstream ran and succeeded.
            upstream_ok = all(
                up in run.results and run.results[up].state == "success"
                for up in task.upstream
            )
            if not upstream_ok:
                run.results[tid] = TaskResult(tid, "upstream_failed", 0)
                continue
            ctx = TaskContext(logical_date=logical_date, xcom=run.xcom)
            result = self._executor.run(task, ctx)
            run.results[tid] = result
            if result.state == "success" and result.value is not None:
                run.xcom[tid] = result.value        # push XCom for downstream
        return run

    def backfill(self, dag: DAG, dates: list[str]) -> list[DagRun]:
        """Run the DAG for a RANGE of past logical dates. Correct because each run
        is a pure function of its logical_date and tasks are idempotent."""
        return [self.run_once(dag, d) for d in dates]


# =============================================================================
# Example DAG: a daily ETL that reads its own logical_date (idempotent)
# =============================================================================

def build_etl_dag() -> DAG:
    """extract >> transform >> [load_db, load_cache]. Every task keys off
    ctx.logical_date, so a run for a given date always produces the same output —
    the property that makes retries and backfills safe."""
    dag = DAG("daily_etl", schedule="@daily")

    def extract(ctx: TaskContext) -> int:
        # Deterministic 'row count' derived from the date — stands in for
        # "pull yesterday's partition". No datetime.now() anywhere.
        return sum(int(c) for c in ctx.logical_date if c.isdigit())

    def transform(ctx: TaskContext) -> int:
        rows = ctx.xcom["extract"]
        return rows * 10

    def load_db(ctx: TaskContext) -> str:
        # Idempotent: "overwrite the partition for this date" — rerunning is safe.
        return f"db<-{ctx.logical_date}:{ctx.xcom['transform']}"

    def load_cache(ctx: TaskContext) -> str:
        return f"cache<-{ctx.logical_date}:{ctx.xcom['transform']}"

    dag.add(Task("extract", extract))
    dag.add(Task("transform", transform))
    dag.add(Task("load_db", load_db))
    dag.add(Task("load_cache", load_cache))
    dag.set_downstream("extract", "transform")
    dag.set_downstream("transform", "load_db")
    dag.set_downstream("transform", "load_cache")
    return dag


# =============================================================================
# Importable, deterministic helper (unit-testable)
# =============================================================================

def is_idempotent(dag: DAG, logical_date: str, runs: int = 3) -> bool:
    """Run the SAME DAG for the SAME logical_date several times and report whether
    the output is identical every time — the definition of an idempotent pipeline.
    Pure/deterministic given the DAG and date."""
    scheduler = Scheduler()
    outputs = []
    for _ in range(runs):
        run = scheduler.run_once(dag, logical_date)
        # The observable output = the XCom values every task produced.
        outputs.append(tuple(sorted(run.xcom.items())))
    return all(o == outputs[0] for o in outputs)


# =============================================================================
# Demos
# =============================================================================

def demo_topological_scheduling() -> None:
    dag = build_etl_dag()
    order = dag.topological_order()
    # extract before transform; transform before both loads; loads in id order.
    assert order.index("extract") < order.index("transform")
    assert order.index("transform") < order.index("load_db")
    assert order.index("transform") < order.index("load_cache")
    print("[ok] topological order honors dependencies:", order)

    run = Scheduler().run_once(dag, "2026-06-01")
    assert run.state == "success"
    assert all(r.state == "success" for r in run.results.values())
    # XCom threaded downstream: extract(=17) -> transform(=170) -> loads.
    assert run.xcom["extract"] == 17          # digit-sum of 2026-06-01
    assert run.xcom["transform"] == 170
    assert run.xcom["load_db"] == "db<-2026-06-01:170"
    print("[ok] DAG run succeeded, XComs threaded:", run.xcom["load_db"])


def demo_cycle_is_rejected() -> None:
    dag = DAG("bad")
    dag.add(Task("a", lambda c: 1))
    dag.add(Task("b", lambda c: 1))
    dag.set_downstream("a", "b")
    dag.set_downstream("b", "a")     # cycle: a->b->a
    rejected = False
    try:
        dag.topological_order()
    except ValueError as e:
        rejected = "cycle" in str(e)
    assert rejected
    print("[ok] a cycle is rejected — a DAG must be acyclic")


def demo_task_retry() -> None:
    attempts = {"n": 0}

    def flaky(ctx: TaskContext) -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:            # fail twice, then succeed
            raise RuntimeError("transient source error")
        return f"loaded:{ctx.logical_date}"

    dag = DAG("retryer")
    dag.add(Task("flaky", flaky, retries=3))     # allow up to 3 retries
    run = Scheduler().run_once(dag, "2026-06-02")
    res = run.results["flaky"]
    assert res.state == "success"
    assert res.attempts == 3                      # succeeded on the 3rd attempt
    print("[ok] flaky task retried and succeeded on attempt", res.attempts)

    # Downstream is blocked when an upstream ultimately FAILS.
    dag2 = DAG("blocker")
    dag2.add(Task("always_fail", lambda c: (_ for _ in ()).throw(
        ValueError("boom")), retries=1))
    dag2.add(Task("downstream", lambda c: "ran"))
    dag2.set_downstream("always_fail", "downstream")
    run2 = Scheduler().run_once(dag2, "2026-06-02")
    assert run2.results["always_fail"].state == "failed"
    assert run2.results["downstream"].state == "upstream_failed"
    assert run2.state == "failed"
    print("[ok] upstream failure blocks downstream (upstream_failed)")


def demo_backfill() -> None:
    dag = build_etl_dag()
    dates = ["2026-06-01", "2026-06-02", "2026-06-03"]
    runs = Scheduler().backfill(dag, dates)
    assert [r.logical_date for r in runs] == dates
    assert all(r.state == "success" for r in runs)
    # Each run is a pure function of its date -> distinct, correct per-day output.
    labels = [r.xcom["load_db"] for r in runs]
    assert labels == ["db<-2026-06-01:170", "db<-2026-06-02:180",
                      "db<-2026-06-03:190"]
    print("[ok] backfill produced correct per-date output:", labels)


def demo_idempotency() -> None:
    dag = build_etl_dag()
    # Re-running the same date many times yields identical output (idempotent).
    assert is_idempotent(dag, "2026-06-01", runs=5) is True
    print("[ok] pipeline is idempotent: same date -> same output every run")


def main() -> None:
    print("=== Airflow DAG-scheduling simulation (a MODEL, not the real"
          " engine) ===\n")
    demo_topological_scheduling()
    print()
    demo_cycle_is_rejected()
    print()
    demo_task_retry()
    print()
    demo_backfill()
    print()
    demo_idempotency()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real Airflow is a SCHEDULER process + a metadata DB (Postgres/MySQL) + an
#   EXECUTOR (Local/Celery/Kubernetes) + workers + a webserver. Here it's all one
#   synchronous in-process loop; there is no DB, no parallelism, no UI.
# - Real scheduling is time-driven: the scheduler continuously re-PARSES DAG
#   files, creates DAG runs when an interval is due, and respects parallelism,
#   pools, and priority weights. We just call run_once(date) directly.
# - Real tasks run in separate processes/pods and communicate state via the
#   metadata DB; XComs are DB rows (keep them SMALL). Our XCom is a dict.
# - Real retries have delay/backoff, and sensors add poke/reschedule/deferrable
#   modes; SLAs, trigger rules (all_success/one_failed/...), and task mapping
#   (dynamic tasks) exist. We model only the core success/retry/upstream logic.
# - Newer Airflow uses data-interval terminology and a triggerer for deferrable
#   operators; managed variants (MWAA, Cloud Composer, Astronomer) wrap all this.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Airflow orchestrates SCHEDULED BATCH DAGs: the scheduler creates a DAG run per
#   date interval and runs each task once all its upstreams succeed; an executor
#   (Local/Celery/Kubernetes) actually runs the work.
# - Each run is keyed to a `logical_date`, NOT wall-clock. Tasks must be a pure
#   function of that interval so retries and BACKFILLS re-run safely and
#   correctly — the demo backfills three dates and proves idempotency.
# - IDEMPOTENCY is non-negotiable: Airflow WILL re-run tasks (retries, backfills).
#   Overwrite the partition / upsert by key; never append blindly or read now().
# - Pass small values via XCom (they live in the metadata DB); for big data pass a
#   POINTER (an object-store path), not the payload.
# - Operationally, page on the SCHEDULER HEARTBEAT first (no heartbeat = nothing
#   runs, silently), then DAG parse time, SLA misses, executor queue depth, and
#   pool saturation. Use Temporal (Day 11) for long-running event-driven
#   workflows, not Airflow.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Apache Airflow — Dags (Core Concepts) — declaring tasks and
#   dependencies, schedule intervals, and logical_date / data intervals —
#   https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dags.html
# - Apache Airflow — Scheduler — how it re-parses DAG files, creates a DAG
#   run per due interval, and triggers ready tasks (parse-time cost) —
#   https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/scheduler.html
# - Apache Airflow — Executor — Local vs Celery vs Kubernetes executors
#   and how tasks actually get run —
#   https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/executor/index.html
# =============================================================================
