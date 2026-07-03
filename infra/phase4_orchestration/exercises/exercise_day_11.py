"""
Exercise — Day 11: Temporal Durable Execution & Replay Determinism

Asked (in various forms) at: Uber, Stripe, Netflix, Coinbase.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a tiny event-sourced durable-execution engine (a MODEL of Temporal) that
can run a workflow to completion, "crash", and REPLAY its event history to the
identical state — proving the workflow is deterministic. Then extend it.

You will implement:
  1. FakeClock          — logical time, advanced only explicitly (no real sleep).
  2. WorkflowContext     — the SDK seam. In "execute" mode it runs activities and
                           APPENDS events; in "replay" mode it returns recorded
                           results from history and RAISES on any mismatch
                           (the determinism check).
  3. WorkflowEngine      — execute(fn, input) -> (result, history); replay(fn,
                           history) -> result, doing NO I/O.

Then the EXTENSION: add durable timers via ctx.sleep(seconds).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is "durable execution" and how does replay make a workflow survive a
    crash without checkpointing its state as a blob?
Q2. Why must workflow code be DETERMINISTIC? Give three things that are BANNED in
    workflow code and where each belongs instead.
Q3. Where does the line between a WORKFLOW and an ACTIVITY go, and why do retries
    live on the activity?
Q4. (WHEN-NOT / WHAT-TO-MONITOR) Name one workload you would NOT run on Temporal
    and what you'd use instead — and name the metric that pages you at 3am for a
    healthy Temporal deployment, and why.
Q5. What exactly is a NonDeterministicError, and what code change or bad practice
    typically causes one after a deploy?

--- ANSWERS ---
A1. Durable execution = the workflow's decisions are EVENT-SOURCED. State isn't
    saved as a checkpointed blob; it's REBUILT by replaying the recorded event
    history through the same workflow code. A crash loses only in-memory state,
    which replay reconstructs, so the workflow resumes at the exact next step.
A2. Because replay re-runs the function from the top and must emit the SAME
    command sequence it emitted before, or it won't line up with recorded
    history. Banned in workflow code: (1) wall-clock — `time.time()`/`datetime.
    now()` -> use `workflow.now()` or an activity; (2) `random` -> use
    `workflow.uuid4()`/side-effect; (3) network/disk I/O -> put it in an ACTIVITY
    (its result is recorded). Also banned: unordered iteration, threads, global
    mutable state, and reordering existing steps.
A3. Workflow = deterministic orchestration/decisions with NO side effects.
    Activity = anything that touches the outside world or can fail / is non-
    deterministic. Retries live on the activity because activities are where
    failure and non-determinism happen; the server enforces the RetryPolicy and
    timeouts and records the eventual result, so the workflow just sees success
    or a final failure — keeping the workflow itself deterministic.
A4. NOT Temporal: high-throughput stream processing (millions/sec, ms budgets) —
    each step is a persisted round-trip; use Kafka + Flink. (Also: scheduled batch
    ETL -> Airflow; trivial fire-and-forget -> a queue.) The 3am metric is
    TASK-QUEUE BACKLOG / schedule-to-start latency: it's the gap between a task
    being queued and a worker picking it up; rising means too few (or wedged)
    workers, and every workflow silently stalls.
A5. NonDeterministicError = on replay, the command the workflow code WANTS to emit
    doesn't match what history recorded (e.g. it wants to schedule activity B but
    history has activity A). Caused by non-determinism in workflow code —
    wall-clock/random/IO branching, unordered iteration — or by changing workflow
    code incompatibly for in-flight executions (reordering/removing steps) without
    the versioning/patch API.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class Event:
    kind: str
    payload: Any = None


class NonDeterministicError(RuntimeError):
    pass


class FakeClock:
    def __init__(self, start: float = 0.0):
        # TODO(you): store start time
        raise NotImplementedError

    def now(self) -> float:
        raise NotImplementedError

    def advance(self, seconds: float) -> None:
        raise NotImplementedError


class WorkflowContext:
    def __init__(self, mode: str, clock: "FakeClock", history: list,
                 activities: Optional[dict] = None):
        # TODO(you): mode ("execute"/"replay"), clock, history, cursor=0,
        # activities dict, commands list, state dict
        raise NotImplementedError

    def execute_activity(self, name: str, *args: Any) -> Any:
        # TODO(you): execute mode -> append ActivityScheduled, call the impl,
        # append ActivityCompleted(result), return result.
        # replay mode -> read next ActivityCompleted from history; if the recorded
        # activity name != name, raise NonDeterministicError; else return result.
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:
        # EXTENSION: execute -> append TimerStarted+TimerFired, advance clock.
        # replay -> read recorded TimerFired, set clock to recorded fire time.
        raise NotImplementedError

    def set_state(self, key: str, value: Any) -> None:
        raise NotImplementedError


class WorkflowEngine:
    def __init__(self, clock: "FakeClock", activities: dict):
        raise NotImplementedError

    def execute(self, fn: Callable, wf_input: Any):
        # TODO(you): history=[WorkflowStarted(input)]; run fn(ctx, input) in
        # execute mode; append WorkflowCompleted(result); return (result, history,
        # state).
        raise NotImplementedError

    def replay(self, fn: Callable, history: list):
        # TODO(you): re-run fn in replay mode against history with NO activities;
        # return (result, state).
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _Clock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class _Ctx:
    def __init__(self, mode, clock, history, activities=None):
        assert mode in ("execute", "replay")
        self.mode = mode
        self._clock = clock
        self._history = history
        self._cursor = 0
        self._activities = activities or {}
        self.commands: list[str] = []
        self.state: dict[str, Any] = {}

    def _next(self, kind):
        while self._cursor < len(self._history):
            ev = self._history[self._cursor]
            self._cursor += 1
            if ev.kind == kind:
                return ev
            if ev.kind in ("ActivityScheduled", "TimerStarted"):
                continue
            raise NonDeterministicError(f"expected {kind}, got {ev.kind}")
        raise NonDeterministicError(f"ran past history expecting {kind}")

    def execute_activity(self, name, *args):
        self.commands.append(f"ScheduleActivity({name})")
        if self.mode == "execute":
            self._history.append(Event("ActivityScheduled", (name, args)))
            result = self._activities[name](*args)
            self._history.append(Event("ActivityCompleted", (name, result)))
            return result
        ev = self._next("ActivityCompleted")
        rec_name, rec_result = ev.payload
        if rec_name != name:
            raise NonDeterministicError(
                f"replay wants {name!r}, history recorded {rec_name!r}")
        return rec_result

    def sleep(self, seconds):
        self.commands.append(f"StartTimer({seconds})")
        if self.mode == "execute":
            self._history.append(Event("TimerStarted", seconds))
            self._clock.advance(seconds)
            self._history.append(Event("TimerFired", self._clock.now()))
        else:
            ev = self._next("TimerFired")
            self._clock._t = ev.payload

    def set_state(self, key, value):
        self.state[key] = value


class _Engine:
    def __init__(self, clock, activities):
        self._clock = clock
        self._activities = activities

    def execute(self, fn, wf_input):
        history = [Event("WorkflowStarted", wf_input)]
        ctx = _Ctx("execute", self._clock, history, self._activities)
        result = fn(ctx, wf_input)
        history.append(Event("WorkflowCompleted", result))
        return result, history, dict(ctx.state)

    def replay(self, fn, history):
        assert history and history[0].kind == "WorkflowStarted"
        wf_input = history[0].payload
        ctx = _Ctx("replay", self._clock, history, activities=None)
        ctx._cursor = 1
        result = fn(ctx, wf_input)
        return result, dict(ctx.state)


def _sample_workflow(ctx, order):
    ctx.execute_activity("charge", order["amount"])
    ctx.sleep(3600)
    label = ctx.execute_activity("ship", order["id"])
    ctx.set_state("label", label)
    ctx.set_state("status", "SHIPPED")
    return "SHIPPED"


def _bad_workflow(ctx, order):
    # branches on a non-recorded value -> replay can diverge
    if order["flag"]:
        ctx.execute_activity("ship", order["id"])
        return "SHIPPED"
    ctx.execute_activity("refund", order["amount"])
    return "REFUNDED"


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    activities = {
        "charge": lambda amt: f"txn:{int(amt)}",
        "ship": lambda oid: f"LBL-{oid}",
        "refund": lambda amt: f"refund:{int(amt)}",
    }

    # 1. execute then replay reaches identical state with NO I/O.
    clock = _Clock()
    engine = _Engine(clock, activities)
    result, history, state = engine.execute(
        _sample_workflow, {"id": "9", "amount": 42.0})
    assert result == "SHIPPED"
    assert state == {"label": "LBL-9", "status": "SHIPPED"}
    # "crash": keep only history, replay through the SAME code, no activities.
    replay_result, replay_state = engine.replay(_sample_workflow, history)
    assert replay_result == result
    assert replay_state == state

    # 2. timer was durably recorded and drives the clock on replay.
    kinds = [e.kind for e in history]
    assert "TimerStarted" in kinds and "TimerFired" in kinds

    # 3. non-determinism is caught on replay.
    clock2 = _Clock()
    engine2 = _Engine(clock2, activities)
    r, hist, _ = engine2.execute(_bad_workflow,
                                 {"id": "7", "amount": 5.0, "flag": True})
    assert r == "SHIPPED"
    # simulate divergence: the branch input flips on replay -> wants refund,
    # history recorded ship.
    hist[0] = Event("WorkflowStarted", {"id": "7", "amount": 5.0, "flag": False})
    raised = False
    try:
        engine2.replay(_bad_workflow, hist)
    except NonDeterministicError:
        raised = True
    assert raised

    # 4. replay performs no I/O: pass activities=None-equivalent and it still works
    #    (already proven above — replay engine ignores activities).


if __name__ == "__main__":
    tests()
    print("All tests passed.")
