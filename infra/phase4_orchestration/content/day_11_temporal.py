"""
=============================================================================
Day 11 — Temporal: Durable Execution, Event-History Replay & Determinism
=============================================================================

Probed at: Uber (Temporal grew out of Uber's Cadence), Stripe, Netflix,
Datadog, Coinbase, Snap, HashiCorp.

Temporal is a DURABLE EXECUTION engine. You write an ordinary function — loops,
if/else, try/except, "sleep for 30 days", "wait for a human to approve" — and
Temporal guarantees it runs to completion EXACTLY as written even if the process
that runs it crashes, is redeployed, or sits idle for a month. It does this by
turning your function into an event-sourced state machine and REPLAYING its
EVENT HISTORY after a crash to rebuild in-memory state. That one idea — replay —
is the whole interview, and it is why workflow code must be DETERMINISTIC.

Python cannot run the real Temporal service (that needs a server + a persistence
store like Cassandra/Postgres + gRPC workers). Below is an IN-PROCESS SIMULATION
of the core mechanism: a tiny event-sourced workflow engine that runs a workflow,
"crashes", and REPLAYS the history to the identical state — proving determinism —
plus an activity retry with exponential backoff on an injected clock.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Two kinds of code, and the split is the point:

  WORKFLOW code   — deterministic orchestration logic. Its every decision must
                    be reproducible from history. NO wall-clock, NO random, NO
                    network/disk, NO global mutable state, NO threads. It may
                    ONLY affect the world by *scheduling activities and timers*.
  ACTIVITY code   — the non-deterministic stuff: HTTP calls, DB writes, sending
                    email, charging a card. Runs once, at-least-once, with
                    retries. Its RESULT is recorded in history.

The server persists an append-only EVENT HISTORY per workflow execution:

    WorkflowExecutionStarted(input)
    ActivityTaskScheduled(charge_card, args)
    ActivityTaskCompleted(result="txn_42")     <- result durably recorded
    TimerStarted(fire_after=3600s)
    TimerFired
    WorkflowExecutionSignaled(name="approve", payload=True)
    ActivityTaskScheduled(ship_order, args)
    ActivityTaskCompleted(result="LBL-9")
    WorkflowExecutionCompleted(result="SHIPPED")

The runtime loop (Temporal calls this "replay"):

    workers poll a TASK QUEUE ── get a WorkflowTask ──► SDK re-runs the workflow
    function FROM THE TOP. Each activity/timer/signal call is intercepted:
      • if history already has its result  -> return the recorded result (no I/O)
      • if not                             -> emit a COMMAND (ScheduleActivity,
                                              StartTimer) and SUSPEND.
    Server applies commands, drives activities on activity workers, appends the
    resulting events, and hands the worker the next WorkflowTask. Re-run again.

Because the function is re-executed from the top on every step and after every
crash, replaying the SAME code against the SAME history MUST reproduce the SAME
sequence of commands. That is the determinism contract. Time and randomness that
matter to control flow must come from the SDK (`workflow.now()`, side-effect,
`workflow.uuid4()`) so their values are recorded and reproduced.

    Sticky execution / cache: workers cache a workflow's in-memory state keyed to
    the task queue so they can apply just the NEW events instead of replaying the
    whole history every task. A cache eviction = a full replay from event 0.

Signals (async input into a running workflow), Queries (read-only peek at
workflow state, must not mutate), and Timers (durable sleeps) are all just events.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- LONG-RUNNING, STATEFUL business processes: order fulfillment, subscription
  billing, KYC/onboarding, "charge, wait 3 days, then ship" — anything that must
  survive process restarts and remember exactly where it was.
- SAGAS / distributed transactions needing compensation: model the happy path as
  plain code and run compensations in `except`/`finally` (see Day 13).
- Human-in-the-loop and event-driven waits: "block until the user approves",
  "wake up in 30 days", expressed as `await signal` / `sleep(30 days)` without a
  cron + database-polling contraption.
- Reliable fan-out/retry orchestration where you want per-step ret/timeout policy
  and full execution history for audit and debugging.
- Anything where "we lost track of which step this order was on after a deploy"
  is an outage. Temporal makes that class of bug structurally impossible.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- HIGH-THROUGHPUT STREAM PROCESSING (millions of events/sec, ms budgets). Each
  workflow step is a persisted round-trip; that overhead is fatal here.
  USE INSTEAD: Kafka + Flink/Kafka Streams (Days 1, 5, 7).
- SCHEDULED BATCH DATA PIPELINES on a fixed cadence over datasets ("run this DAG
  every night, backfill last month"). Temporal can do it but Airflow/Dagster are
  purpose-built for data-aware scheduling and backfills.
  USE INSTEAD: Airflow (Day 12).
- Simple fire-and-forget async jobs with no long-lived state and no orchestration
  ("resize this image"). The workflow machinery is overkill.
  USE INSTEAD: a queue + workers — SQS/Celery/RabbitMQ (Day 3, 4).
- Heavy compute or big data INSIDE workflow code. Workflow code must be light and
  deterministic; do the work in an activity (or Spark), return a handle/result.
- Teams unwilling to respect the determinism constraint. The #1 production
  failure is a NonDeterministicError after someone put `time.time()`,
  `random`, `datetime.now()`, a dict-order dependency, or a code change that
  reorders existing steps into workflow code. If that discipline is a non-starter,
  a managed state machine (AWS Step Functions, Day 13) hides the runtime from you.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
The one that pages you at 3am:
  • TASK-QUEUE BACKLOG + SCHEDULE-TO-START LATENCY
    (`temporal_activity_schedule_to_start_latency`,
     `temporal_workflow_task_schedule_to_start_latency`). This is the gap between
    a task being queued and a worker picking it up. Rising = not enough workers
    (or they're wedged); every workflow silently stalls. This is your capacity
    signal — alert on it before customers notice stuck orders.

Also watch:
  • WORKFLOW & ACTIVITY FAILURE / TIMEOUT rates
    (`temporal_workflow_failed`, `temporal_activity_execution_failed`,
     StartToClose / ScheduleToClose timeout counts). Distinguish activity retries
    (often fine, self-healing) from terminal workflow failures (need a human).
  • WORKER POLL SUCCESS RATE (`temporal_workflow_task_poll_succeed` /
    `..._poll_timeout`). Falling poll-success = workers can't reach the service.
  • STICKY-CACHE EVICTION RATE (`temporal_sticky_cache_total_forced_eviction`,
    cache size). High eviction = constant full-history replays = CPU burn and
    latency; usually means cache too small for concurrent workflows.
  • NONDETERMINISM ERRORS (`temporal_workflow_task_execution_failed` with a
    NonDeterministicError cause). Any nonzero rate after a deploy means someone
    broke the determinism contract — page the on-call, likely a bad rollout.
  • Persistence latency & error rate on the server (the DB is the durability
    substrate), and history size / event count per workflow (giant histories are
    a smell — use continue-as-new).

-----------------------------------------------------------------------------
5. ORCHESTRATOR COMPARISON MATRIX  (Temporal vs Airflow vs cron+queue)
-----------------------------------------------------------------------------
The "which orchestrator?" grid. comp = compensation; DLQ = dead-letter queue.
(Day 13 extends this with Step Functions and the Saga pattern.)

  AXIS          TEMPORAL         AIRFLOW          CRON + QUEUE
  ------------  ---------------  ---------------  --------------
  PROG MODEL    durable code     Python DAG       timer+workers
  TRIGGER       event/signal     schedule/date    cron tick
  DURABILITY    event-sourced    metadata DB      you build it
  REPLAY        full history     re-run by date   none native
  FAILURE       auto retry/comp  task retry/SLA   DIY retry/DLQ
  BEST-FIT      long stateful    batch pipelines  simple periodic

Read it as: TEMPORAL when the unit of work is a LONG-RUNNING, STATEFUL process
that must survive crashes and remember its exact step ("charge, wait 3 days,
ship"). AIRFLOW when it is a SCHEDULED, DATA-AWARE batch pipeline keyed to a
date that you may need to backfill (Day 12). CRON + QUEUE when it is a SIMPLE
periodic job with few steps — great until branches/waits/retries pile up and
you find yourself rebuilding Temporal by hand.

-----------------------------------------------------------------------------
6. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is durable execution / how does Temporal survive a crash?"
A: The workflow's decisions are event-sourced. State isn't checkpointed as a
   blob; it's *rebuilt by replaying the event history* through the same workflow
   code. A crash loses only in-memory state, which replay reconstructs, so the
   workflow resumes at the exact next step.

Q: "Why must workflow code be deterministic? What breaks if it isn't?"
A: Replay re-runs the function from the top and must produce the identical
   command sequence it produced before, or the recorded history won't line up.
   `time.time()`, `random`, `datetime.now()`, iterating an unordered set,
   reading a DB, or reordering steps makes a later run diverge -> the SDK raises
   NonDeterministicError and the workflow is stuck. Anything non-deterministic
   goes in an ACTIVITY (its result is recorded) or via `workflow.now()`/side-
   effect (the value is recorded).

Q: "Workflow vs activity — where does the line go?"
A: Orchestration/decisions = workflow (deterministic, no I/O). Side effects and
   anything that can fail or is non-deterministic = activity (retried, result
   recorded). "If it touches the outside world, it's an activity."

Q: "How do timeouts and retries work?"
A: Activities have ScheduleToStart / StartToClose / ScheduleToClose timeouts and
   a RetryPolicy (initial interval, backoff coefficient, max attempts). The
   SERVER enforces them and re-schedules; the workflow just sees the eventual
   result or a final failure. Workflows can also have run/execution timeouts.

Q: "Signals vs Queries vs Updates?"
A: Signal = async fire-and-forget input that mutates workflow state (recorded).
   Query = synchronous read-only peek at current state (must NOT mutate, not
   recorded). Update = a validated, recorded call that can both mutate and return.

=============================================================================
SIMULATION — a tiny event-sourced durable-execution engine (a MODEL of Temporal)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# --- Injectable clock (so timers/backoff are deterministic, no real sleep) ---

class FakeClock:
    """Logical time. Advances only when the engine advances it — never on its own."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- The durable EVENT HISTORY ------------------------------------------------

@dataclass
class Event:
    """One durable, replayable fact. In real Temporal these are persisted rows."""
    kind: str                       # e.g. "ActivityCompleted", "TimerFired"
    payload: Any = None

    def __repr__(self) -> str:
        return f"{self.kind}({self.payload!r})"


class NonDeterministicError(RuntimeError):
    """Raised when replay's command does not match the recorded history — i.e.
    the workflow code is not deterministic (used wall-clock/random/IO or changed
    incompatibly). This is Temporal's most infamous production error."""


# --- Activity worker: runs side-effecting code with retries + backoff ---------

@dataclass
class RetryPolicy:
    initial_interval: float = 1.0
    backoff: float = 2.0
    max_attempts: int = 5


class ActivityWorker:
    """Executes activities (the ONLY place I/O / non-determinism is allowed) and
    retries them with exponential backoff on the injected clock. Records the
    attempts so tests can inspect the backoff schedule."""

    def __init__(self, clock: FakeClock, impls: dict[str, Callable[..., Any]]):
        self._clock = clock
        self._impls = impls
        self.attempts_log: list[tuple[str, int]] = []   # (activity, attempt#)
        self.backoff_log: list[float] = []              # sleep durations used

    def run(self, name: str, args: tuple, policy: RetryPolicy) -> Any:
        impl = self._impls[name]
        interval = policy.initial_interval
        last_err: Optional[Exception] = None
        for attempt in range(1, policy.max_attempts + 1):
            self.attempts_log.append((name, attempt))
            try:
                return impl(*args)
            except Exception as err:          # activity failed -> retry
                last_err = err
                if attempt == policy.max_attempts:
                    break
                # "sleep" on the injected clock (no real wall-clock sleep).
                self.backoff_log.append(interval)
                self._clock.advance(interval)
                interval *= policy.backoff
        raise RuntimeError(f"activity {name} failed after "
                           f"{policy.max_attempts} attempts: {last_err}")


# --- Workflow context: the SDK seam every workflow call goes through ----------

class WorkflowContext:
    """What the workflow function is allowed to touch. In EXECUTE mode it really
    runs activities/timers and APPENDS events. In REPLAY mode it returns the
    recorded results from history WITHOUT any I/O — and asserts the workflow's
    intent matches history (the determinism check).

    The workflow function is identical in both modes; only this context differs.
    That is exactly how the real SDK works.
    """

    def __init__(self, mode: str, clock: FakeClock,
                 worker: Optional[ActivityWorker],
                 history: list[Event],
                 signals: Optional[list[tuple[str, Any]]] = None):
        assert mode in ("execute", "replay")
        self.mode = mode
        self._clock = clock
        self._worker = worker
        self._history = history           # execute: append here; replay: read here
        self._cursor = 0                  # replay read position
        self._pending_signals = list(signals or [])
        self.commands: list[str] = []     # commands emitted this run (inspection)
        self.state: dict[str, Any] = {}   # queryable workflow state

    # -- replay helper: pull the next recorded event of an expected kind -------
    def _next_recorded(self, expect_kind: str) -> Event:
        while self._cursor < len(self._history):
            ev = self._history[self._cursor]
            self._cursor += 1
            if ev.kind == expect_kind:
                return ev
            # A scheduled marker with no decision value — skip transparently.
            if ev.kind in ("ActivityScheduled", "TimerStarted"):
                continue
            raise NonDeterministicError(
                f"replay expected {expect_kind} but history had {ev.kind}")
        raise NonDeterministicError(f"replay ran past end of history "
                                    f"expecting {expect_kind}")

    # -- durable "sleep": a timer, not a wall-clock sleep ----------------------
    def sleep(self, seconds: float) -> None:
        self.commands.append(f"StartTimer({seconds})")
        if self.mode == "execute":
            self._history.append(Event("TimerStarted", seconds))
            self._clock.advance(seconds)
            self._history.append(Event("TimerFired", self._clock.now()))
        else:
            ev = self._next_recorded("TimerFired")
            # Recorded fire time drives the clock on replay (deterministic time).
            self._clock._t = ev.payload

    # -- schedule an activity: runs once in execute, replayed from history -----
    def execute_activity(self, name: str, *args: Any,
                          policy: Optional[RetryPolicy] = None) -> Any:
        # The command the workflow INTENDS. On replay this must match history.
        self.commands.append(f"ScheduleActivity({name},{args})")
        if self.mode == "execute":
            self._history.append(Event("ActivityScheduled", (name, args)))
            result = self._worker.run(name, args, policy or RetryPolicy())
            self._history.append(Event("ActivityCompleted", (name, result)))
            return result
        # replay: verify the workflow wants the SAME activity that history recorded
        ev = self._next_recorded("ActivityCompleted")
        rec_name, rec_result = ev.payload
        if rec_name != name:
            raise NonDeterministicError(
                f"replay wants activity {name!r} but history recorded "
                f"{rec_name!r} — workflow code is non-deterministic")
        return rec_result

    # -- wait for an async external SIGNAL -------------------------------------
    def wait_signal(self, name: str) -> Any:
        self.commands.append(f"WaitSignal({name})")
        if self.mode == "execute":
            for i, (sig_name, payload) in enumerate(self._pending_signals):
                if sig_name == name:
                    self._pending_signals.pop(i)
                    self._history.append(Event("SignalReceived", (name, payload)))
                    return payload
            raise RuntimeError(f"no pending signal {name!r} (workflow would block)")
        ev = self._next_recorded("SignalReceived")
        rec_name, payload = ev.payload
        if rec_name != name:
            raise NonDeterministicError(
                f"replay wants signal {name!r} but history had {rec_name!r}")
        return payload

    # -- deterministic side-effect for time/randomness the workflow needs ------
    def now(self) -> float:
        """Time that is SAFE inside a workflow: recorded on execute, replayed
        identically. Contrast with time.time(), which would diverge on replay."""
        if self.mode == "execute":
            t = self._clock.now()
            self._history.append(Event("SideEffect", ("now", t)))
            return t
        ev = self._next_recorded("SideEffect")
        _, t = ev.payload
        return t

    # -- queryable state (a Query reads this; must never be mutated by a Query) -
    def set_state(self, key: str, value: Any) -> None:
        self.state[key] = value


# --- The workflow ENGINE: run once, then replay from history ------------------

@dataclass
class WorkflowRun:
    result: Any
    history: list[Event]
    state: dict[str, Any]
    commands: list[str]


class WorkflowEngine:
    """Runs a workflow function to completion (EXECUTE), producing a durable
    history, and can REPLAY a history through the same function to rebuild state.
    """

    def __init__(self, clock: FakeClock, worker: ActivityWorker):
        self._clock = clock
        self._worker = worker

    def execute(self, workflow_fn: Callable[..., Any], wf_input: Any,
                signals: Optional[list[tuple[str, Any]]] = None) -> WorkflowRun:
        history: list[Event] = [Event("WorkflowStarted", wf_input)]
        ctx = WorkflowContext("execute", self._clock, self._worker,
                              history, signals)
        result = workflow_fn(ctx, wf_input)
        history.append(Event("WorkflowCompleted", result))
        return WorkflowRun(result, history, dict(ctx.state), list(ctx.commands))

    def replay(self, workflow_fn: Callable[..., Any],
               history: list[Event]) -> WorkflowRun:
        """Rebuild state by re-running the function against a durable history.
        No ActivityWorker is passed in — replay performs NO I/O, proving state
        is reconstructed purely from recorded facts."""
        assert history and history[0].kind == "WorkflowStarted"
        wf_input = history[0].payload
        ctx = WorkflowContext("replay", self._clock, worker=None,
                              history=history)
        ctx._cursor = 1  # skip WorkflowStarted
        result = workflow_fn(ctx, wf_input)
        return WorkflowRun(result, history, dict(ctx.state), list(ctx.commands))


# =============================================================================
# Example workflows (deterministic orchestration code — the "good" kind)
# =============================================================================

def order_workflow(ctx: WorkflowContext, order: dict) -> str:
    """Charge the card, hold for a review window, then act on an approval signal.
    This is ordinary code — a human reads it top to bottom — yet it is durable
    and survives crashes because every ctx.* call is recorded to history.
    """
    ctx.execute_activity("charge_card", order["amount"],
                         policy=RetryPolicy(initial_interval=1.0, max_attempts=5))
    ctx.sleep(3600)                                   # durable 1h review window
    approved = ctx.wait_signal("approve")             # block on async input
    if approved:
        label = ctx.execute_activity("ship_order", order["id"])
        ctx.set_state("shipping_label", label)
        status = "SHIPPED"
    else:
        ctx.execute_activity("refund", order["amount"])
        status = "REFUNDED"
    ctx.set_state("status", status)
    return status


def bad_nondeterministic_workflow(ctx: WorkflowContext, order: dict) -> str:
    """ANTI-PATTERN. Branches on a NON-RECORDED external value, so replay can
    take a different branch than execute did -> the command sequence diverges
    from history -> NonDeterministicError. This is the bug reviewers hunt for."""
    # `order["live_flag"]` stands in for time.time()/random()/a DB read: a value
    # that is NOT captured in history and can differ between execute and replay.
    if order["live_flag"]:
        ctx.execute_activity("ship_order", order["id"])
        return "SHIPPED"
    ctx.execute_activity("refund", order["amount"])
    return "REFUNDED"


# =============================================================================
# Importable, deterministic helper (unit-testable)
# =============================================================================

def replay_reaches_same_state(workflow_fn: Callable[..., Any],
                              wf_input: Any,
                              signals: Optional[list[tuple[str, Any]]] = None,
                              activities: Optional[dict] = None) -> bool:
    """Run a workflow to completion, then REPLAY its history through the same
    function with NO worker/I/O, and report whether replay reproduces the exact
    same result AND queryable state. Returns True iff the workflow is durable-
    replayable (i.e. deterministic). Pure/deterministic given its inputs."""
    activities = activities or {
        "charge_card": lambda amount: f"txn:{int(amount)}",
        "ship_order": lambda oid: f"LBL-{oid}",
        "refund": lambda amount: f"refund:{int(amount)}",
    }
    clock = FakeClock()
    worker = ActivityWorker(clock, activities)
    engine = WorkflowEngine(clock, worker)
    live = engine.execute(workflow_fn, wf_input, signals)
    # "CRASH": throw away everything except the durable history.
    recovered = engine.replay(workflow_fn, live.history)
    return (recovered.result == live.result
            and recovered.state == live.state)


# =============================================================================
# Demos
# =============================================================================

def demo_durable_execution_and_replay() -> None:
    clock = FakeClock()
    activities = {
        "charge_card": lambda amount: f"txn:{int(amount)}",
        "ship_order": lambda oid: f"LBL-{oid}",
        "refund": lambda amount: f"refund:{int(amount)}",
    }
    worker = ActivityWorker(clock, activities)
    engine = WorkflowEngine(clock, worker)

    order = {"id": "9", "amount": 42.0}
    live = engine.execute(order_workflow, order, signals=[("approve", True)])
    assert live.result == "SHIPPED"
    assert live.state["status"] == "SHIPPED"
    assert live.state["shipping_label"] == "LBL-9"
    print("[ok] workflow ran to completion:", live.result)
    print("     event history:")
    for ev in live.history:
        print("       -", ev)

    # ---- "CRASH": discard in-memory state; keep ONLY the durable history -----
    crashed_state = None  # the worker process died; nothing in memory survives
    assert crashed_state is None

    # ---- REPLAY reconstructs the identical state, performing NO I/O ----------
    recovered = engine.replay(order_workflow, live.history)
    assert recovered.result == live.result
    assert recovered.state == live.state
    # Same code + same history => same command sequence. That's determinism.
    assert recovered.commands == live.commands
    print("[ok] replay rebuilt identical state after crash (no I/O):",
          recovered.state["status"])


def demo_determinism_contract() -> None:
    # The good workflow is replay-safe...
    ok = replay_reaches_same_state(order_workflow, {"id": "1", "amount": 10.0},
                                   signals=[("approve", False)])
    assert ok is True
    print("[ok] deterministic workflow replays to the same state")

    # ...the bad one diverges: execute took the SHIP branch (live_flag True),
    # but we replay its history against a run where the flag flips -> mismatch.
    clock = FakeClock()
    worker = ActivityWorker(clock, {
        "ship_order": lambda oid: f"LBL-{oid}",
        "refund": lambda amount: "refunded",
    })
    engine = WorkflowEngine(clock, worker)
    live = engine.execute(bad_nondeterministic_workflow,
                          {"id": "7", "amount": 5.0, "live_flag": True})
    assert live.result == "SHIPPED"
    # Simulate the non-determinism: on replay the external flag is now False, so
    # the workflow WANTS to call refund, but history recorded ship_order.
    tampered = dict()  # replay must not read live_flag; it re-runs the SAME code
    # We force divergence by flipping the input the code branches on:
    live.history[0] = Event("WorkflowStarted",
                            {"id": "7", "amount": 5.0, "live_flag": False})
    raised = False
    try:
        engine.replay(bad_nondeterministic_workflow, live.history)
    except NonDeterministicError as e:
        raised = True
        print("[ok] non-determinism caught on replay:", str(e)[:60], "...")
    assert raised, "expected NonDeterministicError on divergent replay"
    assert tampered == {}


def demo_activity_retry_with_backoff() -> None:
    clock = FakeClock()
    calls = {"n": 0}

    def flaky_charge(amount: float) -> str:
        calls["n"] += 1
        if calls["n"] < 3:                 # fail twice, succeed on the 3rd
            raise ConnectionError("payment gateway 503")
        return f"txn:{int(amount)}"

    worker = ActivityWorker(clock, {"flaky_charge": flaky_charge})
    policy = RetryPolicy(initial_interval=1.0, backoff=2.0, max_attempts=5)
    result = worker.run("flaky_charge", (100.0,), policy)

    assert result == "txn:100"
    assert calls["n"] == 3                                  # succeeded on attempt 3
    # Exponential backoff between the 3 attempts: slept 1s then 2s (on the clock).
    assert worker.backoff_log == [1.0, 2.0]
    assert clock.now() == 3.0                               # 1 + 2, no real sleep
    print("[ok] activity retried with backoff", worker.backoff_log,
          "-> success on attempt", calls["n"])

    # And an activity that never recovers eventually fails terminally.
    worker2 = ActivityWorker(FakeClock(), {"doomed": lambda: (_ for _ in ()).throw(
        ValueError("permanent"))})
    failed = False
    try:
        worker2.run("doomed", (), RetryPolicy(max_attempts=3))
    except RuntimeError as e:
        failed = "after 3 attempts" in str(e)
    assert failed
    print("[ok] activity exhausted retries -> terminal failure (workflow decides)")


def demo_signal_changes_outcome() -> None:
    # Same workflow, a DENY signal instead of approve, drives the refund branch.
    ok = replay_reaches_same_state(order_workflow, {"id": "2", "amount": 20.0},
                                   signals=[("approve", False)])
    assert ok
    clock = FakeClock()
    worker = ActivityWorker(clock, {
        "charge_card": lambda a: f"txn:{int(a)}",
        "ship_order": lambda o: f"LBL-{o}",
        "refund": lambda a: f"refund:{int(a)}",
    })
    engine = WorkflowEngine(clock, worker)
    denied = engine.execute(order_workflow, {"id": "2", "amount": 20.0},
                            signals=[("approve", False)])
    assert denied.result == "REFUNDED"
    # A "Query" reads current state without mutating it.
    assert denied.state["status"] == "REFUNDED"
    assert "shipping_label" not in denied.state
    print("[ok] deny signal routed workflow to REFUNDED via the refund activity")


def main() -> None:
    print("=== Temporal durable-execution simulation (a MODEL, not the real"
          " engine) ===\n")
    demo_durable_execution_and_replay()
    print()
    demo_determinism_contract()
    print()
    demo_activity_retry_with_backoff()
    print()
    demo_signal_changes_outcome()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real Temporal is a SERVER cluster (History, Matching, Frontend, Worker
#   services) backed by a persistence store (Cassandra/Postgres/MySQL) + an
#   optional Elasticsearch for visibility. Here the "history" is a Python list in
#   one process; there is no server, no gRPC, no task queue matching.
# - Real workers POLL task queues over the network and cache workflow state
#   ("sticky" execution) so they replay only NEW events, not the whole history
#   each task. We re-run from the top every time for clarity.
# - Real determinism enforcement uses a versioning/patch API (`workflow.patched`)
#   so you can change workflow code safely for in-flight executions; we model
#   only the failure, not the safe-change path.
# - Real activities run in separate processes/hosts, at-least-once, with server-
#   enforced timeouts (schedule-to-start/start-to-close/schedule-to-close) and
#   heartbeats for long activities. Our ActivityWorker is a synchronous loop.
# - Real timers/signals/queries are durable RPCs through the server; giant
#   histories are truncated via continue-as-new. None of that is modeled here.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - DURABLE EXECUTION = event-sourced workflows. State is not checkpointed; it is
#   REBUILT by REPLAYING the event history through the same code. A crash loses
#   only memory, which replay reconstructs — the demo proves it exactly.
# - Therefore workflow code MUST be DETERMINISTIC: no wall-clock, random, IO, or
#   unordered iteration. Replay must emit the same command sequence or you get a
#   NonDeterministicError (the demo triggers one on purpose).
# - The workflow/activity split IS the design: orchestration (deterministic, no
#   side effects) in the workflow; every side effect / non-deterministic call in
#   an ACTIVITY, whose result is recorded and whose failures are retried.
# - Retries live on the activity (RetryPolicy + timeouts, server-enforced) with
#   exponential backoff; timers, signals, and queries are all just events. The
#   workflow just sees the eventual result.
# - Operationally, the signal that pages you is TASK-QUEUE BACKLOG / schedule-to-
#   start latency (not enough workers = every workflow stalls); also watch
#   workflow/activity failures & timeouts, poll success, sticky-cache eviction,
#   and any NonDeterministicError after a deploy.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Temporal — Workflow Definition (Deterministic Constraints) — why
#   workflow code must be deterministic and exactly what breaks replay
#   (wall-clock, random, IO, unordered iteration) —
#   https://docs.temporal.io/workflow-definition
# - Temporal — Workflow Execution overview — how durable state is rebuilt
#   by replaying the event history, plus the command/task lifecycle —
#   https://docs.temporal.io/workflow-execution
# =============================================================================
