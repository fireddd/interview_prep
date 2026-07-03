"""
Exercise — Day 13: Orchestration Patterns — the "which orchestrator?" decision

Asked (in various forms) at: Amazon, Uber, DoorDash, Netflix.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two parts:
  1. Implement `recommend_orchestrator(req)` — a deterministic decision guide that
     routes a set of requirements to one of: 'Temporal', 'Airflow',
     'Step Functions', 'cron+queue', 'Saga', 'Flink (not an orchestrator)'.
  2. Implement a tiny `Saga` that runs steps forward and, on a step failure, runs
     the COMPENSATIONS of already-committed steps in REVERSE order, leaving the
     system consistent.

Then the EXTENSION: extend the router so that when a workload is long-running +
event-driven AND the team is AWS-serverless-first, it recommends 'Step Functions'
instead of 'Temporal'.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Give the one-line identity of each: Temporal, Airflow, Step Functions,
    cron+queue, Saga.
Q2. You must orchestrate: charge a card, wait (possibly hours) for a warehouse
    confirmation signal, then ship, with compensation on failure. Which tool, and
    why NOT Airflow?
Q3. (WHEN-NOT) When would you NOT reach for a saga, and what do you use instead?
    And what is the single hardest thing to MONITOR about a saga?
Q4. Why is "just use cron + a queue for everything" a trap, and when should you
    graduate off it?
Q5. Saga vs two-phase commit (2PC): what does each trade away?

--- ANSWERS ---
A1. Temporal = durable, long-running, event-driven WORKFLOWS (business processes
    that survive crashes and block on signals). Airflow = scheduled batch DAGs
    over date partitions with backfills (data pipelines). Step Functions = an
    AWS-managed serverless state machine (ASL). cron+queue = simple periodic jobs,
    lowest ceremony, you own everything. Saga = a PATTERN for a distributed
    transaction across services using local txns + compensations.
A2. Temporal (or a Step Functions saga on AWS). It's long-running, stateful, blocks
    on an async signal for hours, and needs compensation — a durable workflow
    expresses this as plain code with try/except compensations. NOT Airflow: an
    Airflow run is a scheduled BATCH over a date partition, not a durable process
    that blocks on a human signal for hours and survives restarts mid-wait.
A3. Don't use a saga when a single ACID transaction suffices (one DB — just use a
    transaction), or when a step has no sane compensation (an irreversible
    external side effect). Instead use a local DB transaction, or redesign so the
    irreversible step is last / idempotent. The hardest thing to monitor is
    COMPENSATION FAILURES: a compensation that itself fails leaves the system
    inconsistent and needs human intervention — alert on it specifically.
A4. cron+queue has no built-in dependencies, long-lived state, human waits,
    visibility, or backfill — you end up hand-rolling all of that, badly, as the
    workflow grows. Graduate to a real orchestrator (Temporal/Airflow) the moment
    you need branching, long waits, human steps, retries-with-visibility, or
    backfills.
A5. 2PC uses a coordinator holding LOCKS across all participants — it trades away
    availability and scalability (and struggles across heterogeneous stores) for
    strong consistency/isolation. A saga trades away isolation and strong
    consistency (you get EVENTUAL consistency, no isolation) for availability and
    scalability, using local transactions plus compensations.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class Requirements:
    long_running: bool = False
    event_driven: bool = False
    scheduled_batch: bool = False
    needs_backfill: bool = False
    streaming: bool = False
    distributed_txn: bool = False
    simple_periodic: bool = False
    aws_serverless_ok: bool = False
    high_throughput_tiny: bool = False


def recommend_orchestrator(req: Requirements) -> str:
    # TODO(you): route requirements -> one of 'Temporal', 'Airflow',
    # 'Step Functions', 'cron+queue', 'Saga', 'Flink (not an orchestrator)'.
    # Order matters: disqualifiers (streaming) and strong signals first.
    raise NotImplementedError


@dataclass
class SagaStep:
    name: str
    action: Callable
    compensation: Callable


class Saga:
    def __init__(self, steps: list):
        raise NotImplementedError

    def run(self, ledger: dict) -> dict:
        # TODO(you): run steps forward; on failure, compensate committed steps in
        # REVERSE. Return {"succeeded": bool, "committed": [...],
        # "compensated": [...], "failed_step": name|None}.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _recommend(req: Requirements) -> str:
    if req.streaming:
        return "Flink (not an orchestrator)"
    if req.distributed_txn:
        return "Saga"
    if req.long_running and req.event_driven:
        if req.aws_serverless_ok:            # EXTENSION
            return "Step Functions"
        return "Temporal"
    if req.scheduled_batch or req.needs_backfill:
        return "Airflow"
    if req.high_throughput_tiny:
        return "cron+queue"
    if req.simple_periodic:
        return "cron+queue"
    if req.long_running:
        return "Step Functions" if req.aws_serverless_ok else "Temporal"
    return "cron+queue"


class _Saga:
    def __init__(self, steps: list):
        self._steps = steps

    def run(self, ledger: dict) -> dict:
        committed = []
        for step in self._steps:
            try:
                step.action(ledger)
                committed.append(step)
            except Exception:
                compensated = []
                for done in reversed(committed):
                    done.compensation(ledger)
                    compensated.append(done.name)
                return {"succeeded": False,
                        "committed": [s.name for s in committed],
                        "compensated": compensated,
                        "failed_step": step.name}
        return {"succeeded": True,
                "committed": [s.name for s in committed],
                "compensated": [], "failed_step": None}


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # 1. routing across scenarios.
    assert _recommend(Requirements(long_running=True, event_driven=True)) \
        == "Temporal"
    assert _recommend(Requirements(scheduled_batch=True, needs_backfill=True)) \
        == "Airflow"
    assert _recommend(Requirements(simple_periodic=True)) == "cron+queue"
    assert _recommend(Requirements(streaming=True)) \
        == "Flink (not an orchestrator)"
    assert _recommend(Requirements(distributed_txn=True)) == "Saga"
    assert _recommend(Requirements(high_throughput_tiny=True)) == "cron+queue"

    # 2. EXTENSION: AWS-serverless-first long-running + event-driven -> Step Fns.
    assert _recommend(Requirements(long_running=True, event_driven=True,
                                   aws_serverless_ok=True)) == "Step Functions"

    # 3. anti-patterns: never the wrong tool.
    assert _recommend(Requirements(long_running=True, event_driven=True)) \
        != "Airflow"
    assert _recommend(Requirements(scheduled_batch=True)) != "Temporal"

    # 4. saga happy path commits all.
    ledger = {"charged": False, "reserved": False, "shipped": False}
    ok_steps = [
        SagaStep("charge", lambda l: l.__setitem__("charged", True),
                 lambda l: l.__setitem__("charged", False)),
        SagaStep("reserve", lambda l: l.__setitem__("reserved", True),
                 lambda l: l.__setitem__("reserved", False)),
        SagaStep("ship", lambda l: l.__setitem__("shipped", True),
                 lambda l: l.__setitem__("shipped", False)),
    ]
    res = _Saga(ok_steps).run(ledger)
    assert res["succeeded"]
    assert res["committed"] == ["charge", "reserve", "ship"]
    assert ledger == {"charged": True, "reserved": True, "shipped": True}

    # 5. saga compensation in reverse on failure.
    ledger2 = {"charged": False, "reserved": False, "shipped": False}
    bad_steps = [
        SagaStep("charge", lambda l: l.__setitem__("charged", True),
                 lambda l: l.__setitem__("charged", False)),
        SagaStep("reserve", lambda l: l.__setitem__("reserved", True),
                 lambda l: l.__setitem__("reserved", False)),
        SagaStep("ship", lambda l: (_ for _ in ()).throw(RuntimeError("no carrier")),
                 lambda l: l.__setitem__("shipped", False)),
    ]
    res2 = _Saga(bad_steps).run(ledger2)
    assert not res2["succeeded"]
    assert res2["failed_step"] == "ship"
    assert res2["compensated"] == ["reserve", "charge"]     # reverse order
    assert ledger2 == {"charged": False, "reserved": False, "shipped": False}


if __name__ == "__main__":
    tests()
    print("All tests passed.")
