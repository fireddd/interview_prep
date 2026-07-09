"""
=============================================================================
CAPSTONE — Order Fulfillment Orchestrator (durable execution, end to end)
=============================================================================

Probed at: Uber, Stripe, Netflix, Amazon, Airbnb, Coinbase, Databricks.

Phase 4 taught durable execution (Temporal, day 11), scheduled batch
orchestration (Airflow, day 12), and the "which orchestrator?" decision plus
the Saga pattern (day 13). This capstone drives one order-fulfillment domain
through all three and proves the ideas interviewers actually test: event-
history REPLAY and why workflow code must be DETERMINISTIC, a SAGA that unwinds
with compensating transactions when a step fails, an Airflow-style DAG with
topological scheduling / backfill / idempotent retries, and a
recommend_orchestrator router.

IMPORTANT — this is an IN-PROCESS SIMULATION. There is no Temporal server, no
Airflow scheduler, no persistence store, no gRPC workers. "Crash" and "replay"
are function calls; the clock is INJECTED (no wall clock, no sleeps). A real
engine adds a durable event store (Cassandra/Postgres), sharded task queues,
worker fleets, timers that survive months, and visibility APIs. We model the
MECHANISM so replay-determinism and saga-compensation are deterministic and
testable — never claim this *is* Temporal/Airflow.

-----------------------------------------------------------------------------
DURABLE EXECUTION BY REPLAY (Temporal, day 11)
-----------------------------------------------------------------------------
A workflow is re-derived from its EVENT HISTORY. Each activity call is indexed
by sequence; on replay, a call whose result is already in history returns that
recorded result WITHOUT re-executing the side effect. That is what a crash-safe
"exactly-once activity" means — and it only works if the workflow takes the
SAME path every replay, i.e. it is DETERMINISTIC. Branch on a raw clock/random
and replay diverges, tripping a non-determinism error.

-----------------------------------------------------------------------------
SAGA (day 13) & AIRFLOW DAG (day 12)
-----------------------------------------------------------------------------
A Saga runs forward steps; if step k fails, it runs the COMPENSATIONS of steps
1..k-1 in reverse to leave the system consistent. An Airflow DAG schedules
tasks in topological order over DATE PARTITIONS, supports BACKFILL, and retries
failed tasks — which is safe only if each task is IDEMPOTENT.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


# --- Injected clock ---------------------------------------------------------

class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


# --- Temporal-style durable workflow engine (day 11) ------------------------

class NonDeterministicError(Exception):
    """Raised when a replay diverges from recorded history — the workflow took
    a different path than it did originally (the cardinal Temporal sin)."""


class WorkflowCrash(Exception):
    """Simulated worker crash mid-workflow."""


@dataclass
class WorkflowContext:
    """Threads history through a workflow run. On the FIRST run, activities
    execute (real side effects) and their results are appended to history. On
    REPLAY, activities already in history return the recorded result with no
    side effect — that is how completed work is not redone after a crash."""

    history: list[tuple[str, str]]      # [(activity_name, result), ...]
    exec_log: list[str]                 # activities actually executed this run
    crash_after: int | None = None
    seq: int = 0

    def execute_activity(self, name: str, fn: Callable[[], str]) -> str:
        i = self.seq
        self.seq += 1
        if i < len(self.history):
            recorded_name, recorded_result = self.history[i]
            if recorded_name != name:
                raise NonDeterministicError(
                    f"seq {i}: history has {recorded_name!r} but workflow asked "
                    f"for {name!r} — non-deterministic path")
            return recorded_result  # REPLAY: no re-execution
        result = fn()               # first execution: real side effect
        self.exec_log.append(name)
        self.history.append((name, result))
        if self.crash_after is not None and len(self.exec_log) >= self.crash_after:
            raise WorkflowCrash(f"crashed after {self.crash_after} activities")
        return result


def run_workflow(wf: Callable[[WorkflowContext], str],
                 history: list[tuple[str, str]],
                 crash_after: int | None = None) -> tuple[str | None, list[str]]:
    """Run (or replay) a workflow against a mutable history. Returns
    (result_or_None_on_crash, activities_executed_this_run)."""
    ctx = WorkflowContext(history=history, exec_log=[], crash_after=crash_after)
    try:
        result = wf(ctx)
        return result, ctx.exec_log
    except WorkflowCrash:
        return None, ctx.exec_log


def order_workflow(ctx: WorkflowContext) -> str:
    """Deterministic order fulfillment: same activities, same order, always."""
    ctx.execute_activity("reserve_inventory", lambda: "reserved")
    ctx.execute_activity("charge_payment", lambda: "charged")
    ctx.execute_activity("ship_order", lambda: "shipped")
    return "fulfilled"


# --- Saga with compensating transactions (day 13) ---------------------------

@dataclass
class SagaStep:
    name: str
    action: Callable[[], None]
    compensation: Callable[[], None]


@dataclass
class Saga:
    """Runs steps forward; on a failure, compensates the already-completed
    steps in REVERSE order — the standard way to get atomicity across services
    that have no shared transaction."""

    steps: list[SagaStep]

    def run(self) -> tuple[bool, list[str]]:
        done: list[SagaStep] = []
        trail: list[str] = []
        for step in self.steps:
            try:
                step.action()
                done.append(step)
                trail.append(f"do:{step.name}")
            except Exception:
                # unwind: compensate completed steps newest-first
                for prev in reversed(done):
                    prev.compensation()
                    trail.append(f"undo:{prev.name}")
                return False, trail
        return True, trail


# --- Airflow-style DAG: topo schedule, backfill, idempotent retry (day 12) --

@dataclass
class DAG:
    tasks: dict[str, list[str]] = field(default_factory=dict)  # task -> upstreams

    def add(self, task: str, upstreams: list[str] | None = None) -> None:
        self.tasks[task] = list(upstreams or [])

    def topological_order(self) -> list[str]:
        """Kahn's algorithm — a task runs only after all upstreams. Raises on a
        cycle (a DAG must be acyclic)."""
        indeg = {t: 0 for t in self.tasks}
        for t, ups in self.tasks.items():
            for _ in ups:
                indeg[t] += 1
        ready = sorted(t for t, d in indeg.items() if d == 0)
        order: list[str] = []
        while ready:
            t = ready.pop(0)
            order.append(t)
            for other, ups in self.tasks.items():
                if t in ups:
                    indeg[other] -= 1
                    if indeg[other] == 0:
                        ready.append(other)
            ready.sort()
        if len(order) != len(self.tasks):
            raise ValueError("cycle detected — not a DAG")
        return order


def run_with_retry(task: Callable[[], bool], max_attempts: int) -> tuple[bool, int]:
    """Retry a task until it succeeds or attempts run out. Safe ONLY because
    the task is idempotent (see IdempotentLoad below)."""
    for attempt in range(1, max_attempts + 1):
        if task():
            return True, attempt
    return False, max_attempts


class IdempotentLoad:
    """A date-partitioned load that DELETES the partition before inserting, so
    a retry (or a backfill re-run) produces the same result — never doubles."""

    def __init__(self) -> None:
        self.partitions: dict[str, int] = {}

    def load(self, date: str, rows: int) -> None:
        self.partitions[date] = rows  # overwrite, not append -> idempotent


# --- The decision: which orchestrator? --------------------------------------

@dataclass(frozen=True)
class Requirements:
    long_running_stateful: bool = False   # waits days, human steps, retries
    scheduled_batch: bool = False         # date-partitioned data pipelines
    distributed_txn_rollback: bool = False  # multi-service atomicity
    simple_periodic: bool = False         # one small recurring job


def recommend_orchestrator(req: Requirements) -> str:
    """Route requirements to the right tool. Order encodes priority: durable
    stateful logic -> Temporal; cross-service rollback -> Saga; date-batch ->
    Airflow; otherwise a simple recurring job -> cron+queue."""
    if req.long_running_stateful:
        return "Temporal"
    if req.distributed_txn_rollback:
        return "Saga"
    if req.scheduled_batch:
        return "Airflow"
    return "cron+queue"


# --- Demos ------------------------------------------------------------------

def demo_replay_skips_completed_activities() -> None:
    print("Demo 1: crash mid-workflow, replay — completed activities NOT re-run")
    history: list[tuple[str, str]] = []
    # First run crashes after 2 activities; those 2 are persisted in history.
    result, executed = run_workflow(order_workflow, history, crash_after=2)
    assert result is None, "workflow crashed before finishing"
    assert executed == ["reserve_inventory", "charge_payment"], executed
    assert len(history) == 2

    # Replay from the SAME history: first 2 come from history (no side effects),
    # only ship_order actually executes.
    result2, executed2 = run_workflow(order_workflow, history)
    assert result2 == "fulfilled"
    assert executed2 == ["ship_order"], executed2  # payment NOT charged twice
    assert len(history) == 3
    print(f"  run1 executed {executed} then crashed; replay executed only "
          f"{executed2} -> no double charge")


def demo_nondeterminism_breaks_replay_then_fix() -> None:
    print("Demo 2: non-deterministic workflow breaks replay; deterministic fix works")
    clock = FakeClock(now=0.0)

    def bad_workflow(ctx: WorkflowContext) -> str:
        # BUG: branch on the live clock read INSIDE workflow code.
        if clock.now() < 100:
            ctx.execute_activity("path_A", lambda: "A")
        else:
            ctx.execute_activity("path_B", lambda: "B")
        return "done"

    hist: list[tuple[str, str]] = []
    run_workflow(bad_workflow, hist)          # t=0 -> records path_A
    clock.advance(200)                         # clock moved before replay
    try:
        run_workflow(bad_workflow, hist)      # t=200 -> asks path_B, history=path_A
        raise AssertionError("expected NonDeterministicError")
    except NonDeterministicError as e:
        print(f"  replay diverged: {e}")

    # FIX: read the time THROUGH an activity so the value is recorded in history
    # and replays identically.
    clock2 = FakeClock(now=0.0)

    def good_workflow(ctx: WorkflowContext) -> str:
        snap = ctx.execute_activity("read_clock", lambda: str(clock2.now()))
        if float(snap) < 100:
            ctx.execute_activity("path_A", lambda: "A")
        else:
            ctx.execute_activity("path_B", lambda: "B")
        return "done"

    hist2: list[tuple[str, str]] = []
    r1, _ = run_workflow(good_workflow, hist2)  # records read_clock=0.0, path_A
    clock2.advance(200)                          # move the clock
    r2, exec2 = run_workflow(good_workflow, hist2)  # replay uses recorded 0.0
    assert r1 == r2 == "done" and exec2 == [], "replay reproduced the path, no re-exec"
    print("  fixed: time read via activity is recorded -> replay stays on path_A")


def demo_saga_happy_and_compensation() -> None:
    print("Demo 3: saga unwinds with compensations when step 3 fails")
    state = {"inventory": 10, "charged": 0, "label": None, "notified": False}

    def make_saga(fail_ship: bool) -> Saga:
        def ship_action() -> None:
            if fail_ship:
                raise RuntimeError("carrier rejected shipment")
            state["label"] = "LABEL-1"
        return Saga([
            SagaStep("reserve",
                     lambda: state.__setitem__("inventory", state["inventory"] - 1),
                     lambda: state.__setitem__("inventory", state["inventory"] + 1)),
            SagaStep("charge",
                     lambda: state.__setitem__("charged", 50),
                     lambda: state.__setitem__("charged", 0)),
            SagaStep("ship", ship_action,
                     lambda: state.__setitem__("label", None)),
        ])

    # Happy path.
    ok, trail = make_saga(fail_ship=False).run()
    assert ok and state == {"inventory": 9, "charged": 50, "label": "LABEL-1",
                            "notified": False}, state
    print(f"  happy path: {trail}")

    # Failure at ship -> compensate charge then reserve, restoring state.
    state.update(inventory=10, charged=0, label=None)
    ok2, trail2 = make_saga(fail_ship=True).run()
    assert ok2 is False
    assert trail2 == ["do:reserve", "do:charge", "undo:charge", "undo:reserve"], trail2
    assert state["inventory"] == 10 and state["charged"] == 0, state
    print(f"  ship failed -> unwound: {trail2}; state restored to consistent")


def demo_airflow_dag_backfill_idempotent_retry() -> None:
    print("Demo 4: DAG topo schedule + date backfill + idempotent retry")
    dag = DAG()
    dag.add("extract")
    dag.add("transform", ["extract"])
    dag.add("load", ["transform"])
    dag.add("report", ["load"])
    order = dag.topological_order()
    assert order == ["extract", "transform", "load", "report"], order
    assert order.index("extract") < order.index("transform") < order.index("load")
    print(f"  topological order: {order}")

    # A cycle is rejected.
    bad = DAG(); bad.add("a", ["b"]); bad.add("b", ["a"])
    try:
        bad.topological_order(); raise AssertionError("cycle not caught")
    except ValueError as e:
        print(f"  cycle rejected: {e}")

    # Backfill three logical dates; idempotent so a re-run doesn't double.
    loader = IdempotentLoad()
    for date in ["2026-01-01", "2026-01-02", "2026-01-03"]:
        loader.load(date, rows=100)
    loader.load("2026-01-02", rows=100)  # backfill re-run of one date
    assert loader.partitions == {"2026-01-01": 100, "2026-01-02": 100,
                                 "2026-01-03": 100}, loader.partitions
    print(f"  backfilled 3 dates; re-running 01-02 stayed idempotent: {loader.partitions}")

    # A flaky task: fails once, succeeds on retry (safe only because idempotent).
    attempts = {"n": 0}

    def flaky() -> bool:
        attempts["n"] += 1
        return attempts["n"] >= 2  # fails attempt 1, ok on attempt 2

    ok, used = run_with_retry(flaky, max_attempts=3)
    assert ok and used == 2, used
    print(f"  flaky task succeeded on attempt {used}")


def demo_recommend_orchestrator() -> None:
    print("Demo 5: recommend_orchestrator routes scenarios correctly")
    cases = [
        (Requirements(long_running_stateful=True), "Temporal"),
        (Requirements(distributed_txn_rollback=True), "Saga"),
        (Requirements(scheduled_batch=True), "Airflow"),
        (Requirements(simple_periodic=True), "cron+queue"),
        # priority: durable stateful wins even when batch is also set
        (Requirements(long_running_stateful=True, scheduled_batch=True), "Temporal"),
    ]
    for req, expected in cases:
        got = recommend_orchestrator(req)
        assert got == expected, f"{req} -> {got}, expected {expected}"
        print(f"  {expected:10s} <- {req}")


def main() -> None:
    demo_replay_skips_completed_activities()
    print()
    demo_nondeterminism_breaks_replay_then_fix()
    print()
    demo_saga_happy_and_compensation()
    print()
    demo_airflow_dag_backfill_idempotent_retry()
    print()
    demo_recommend_orchestrator()
    print("\nCapstone passed: replay skips completed activities, non-determinism "
          "breaks then fixes replay, saga compensations unwind, DAG backfill + "
          "idempotent retry, and orchestrator choice all proven.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Durable execution = rebuild workflow state by REPLAYING its event history;
#   activities already in history are not re-executed, so a crash never double-
#   charges — that's the whole value of Temporal's model.
# - Replay only works if workflow code is DETERMINISTIC: never branch on a raw
#   clock/random/UUID; read them THROUGH an activity so the value is recorded.
# - A Saga gives cross-service atomicity without a shared transaction: run
#   forward, and on failure compensate completed steps in reverse order.
# - An Airflow DAG schedules tasks in topological order over date partitions;
#   retries and backfills are safe ONLY if each task is idempotent (overwrite,
#   don't append).
# - The choice is mechanical: durable stateful logic -> Temporal; cross-service
#   rollback -> Saga; date-partitioned batch -> Airflow; simple periodic -> cron.
# =============================================================================
